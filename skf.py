import sys, re, sqlite3, unicodedata, os
import fitz
from rapidfuzz import fuzz
import pandas as pd

PDF_PATH = "data_skd.pdf"   # <-- GANTI dengan nama file PDF kamu
DB_PATH  = "skd.db"

ALIAS = {
    "pai": "pendidikan agama islam",
    "pend agama islam": "pendidikan agama islam",
    "s1": "s1", "s-1": "s1", "s.1": "s1", "sarjana": "s1",
}

def norm(s: str) -> str:
    if not s: return ""
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode()
    s = s.lower()
    s = re.sub(r"\bs[\-\.\s]?1\b", "s1", s)
    s = re.sub(r"[^a-z0-9\s]", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    for k, v in ALIAS.items():
        if k in s: s = s.replace(k, v)
    return s

# ============================================================
# BANNER
# ============================================================
BANNER = r"""
 ██████╗██████╗ ███╗   ██╗███████╗
██╔════╝██╔══██╗████╗  ██║██╔════╝
██║     ██████╔╝██╔██╗ ██║███████╗
██║     ██╔═══╝ ██║╚██╗██║╚════██║
╚██████╗██║     ██║ ╚████║███████║
 ╚═════╝╚═╝     ╚═╝  ╚═══╝╚══════╝
"""

def tampilkan_banner():
    print(BANNER)
    print("            ─── ANALISIS NILAI ───")
    print("        Seleksi Kompetensi Dasar CPNS")
    print("=" * 60)

# ============================================================
# BUILD DB DARI PDF
# ============================================================
def parse_header(text, state):
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    def ambil(label):
        for i, ln in enumerate(lines):
            if re.search(rf"^{label}\s*:", ln, re.I):
                val = re.sub(rf"^{label}\s*:\s*", "", ln, flags=re.I).strip()
                val = re.sub(r"^\d+\s*[-–]?\s*", "", val).strip()
                j = i + 1
                while not val and j < len(lines) and not re.match(r"^(Jabatan|Lokasi|Jenis|Pendidikan|Halaman)\s*:", lines[j], re.I):
                    val = lines[j]; j += 1
                return val
        return None
    inst = ambil("Instansi"); jab = ambil("Jabatan Formasi"); lok = ambil("Lokasi Formasi")
    for i, ln in enumerate(lines):
        if re.search(r"^Lokasi Formasi\s*:", ln, re.I):
            nxt = lines[i+1] if i+1 < len(lines) else ""
            if nxt and not re.match(r"^(Jenis|Pendidikan|Halaman|No\b)", nxt, re.I):
                lok = f"{lok} {nxt}".strip()
    if inst: state["instansi"] = inst
    if jab:  state["jabatan"]  = jab
    if lok:  state["lokasi"]   = lok

def bersih(x):
    return re.sub(r"\s+", " ", str(x)).strip() if x is not None else ""

def ekstrak_baris(page):
    hasil = []
    try: tables = page.find_tables()
    except Exception: tables = []
    for t in tables:
        rows = t.extract()
        prev = None
        for r in rows:
            if not r: continue
            r = [bersih(c) for c in r]
            if len(r) >= 4 and (r[0].lower() == "no" or "no peserta" in " ".join(r[:3]).lower()):
                continue
            ada_nopes = any(re.fullmatch(r"\d{15,20}", c) for c in r)
            if ada_nopes:
                idx = next(i for i, c in enumerate(r) if re.fullmatch(r"\d{15,20}", c))
                no_peserta = r[idx]
                no = r[idx-1] if idx-1 >= 0 else ""
                nama = r[idx+1] if idx+1 < len(r) else ""
                pend = r[idx+2] if idx+2 < len(r) else ""
                tahun = r[idx+3] if idx+3 < len(r) else ""
                twk = r[idx+4] if idx+4 < len(r) else ""
                tiu = r[idx+5] if idx+5 < len(r) else ""
                tkp = r[idx+6] if idx+6 < len(r) else ""
                total = r[idx+7] if idx+7 < len(r) else ""
                ket = r[idx+8] if idx+8 < len(r) else ""
                row = dict(no=no, no_peserta=no_peserta, nama=nama, pendidikan=pend,
                           tahun=tahun, twk=twk, tiu=tiu, tkp=tkp, total=total, ket=ket)
                hasil.append(row); prev = row
            elif prev is not None and any(r):
                tambahan = " ".join(c for c in r if c)
                if tambahan and not re.fullmatch(r"[\d\s]+", tambahan):
                    prev["pendidikan"] = (prev["pendidikan"] + " " + tambahan).strip()
    return hasil

def build_db():
    con = sqlite3.connect(DB_PATH); cur = con.cursor()
    cur.execute("""CREATE TABLE IF NOT EXISTS peserta (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        instansi TEXT, lokasi TEXT, jabatan TEXT,
        no INTEGER, no_peserta TEXT, nama TEXT, pendidikan TEXT,
        tahun TEXT, twk TEXT, tiu TEXT, tkp TEXT, total TEXT, ket TEXT,
        daerah_norm TEXT, pend_norm TEXT)""")
    cur.execute("DELETE FROM peserta")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_daerah ON peserta(daerah_norm)")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_pend ON peserta(pend_norm)")

    doc = fitz.open(PDF_PATH)
    total_hal = len(doc)
    print(f"Total halaman PDF: {total_hal}")
    state = {"instansi": "", "lokasi": "", "jabatan": ""}
    batch = []
    for i, page in enumerate(doc):
        text = page.get_text("text")
        parse_header(text, state)
        for b in ekstrak_baris(page):
            daerah_gabung = f"{state['instansi']} {state['lokasi']} {state['jabatan']}"
            batch.append((state["instansi"], state["lokasi"], state["jabatan"],
                          b["no"], b["no_peserta"], b["nama"], b["pendidikan"],
                          b["tahun"], b["twk"], b["tiu"], b["tkp"], b["total"], b["ket"],
                          norm(daerah_gabung), norm(b["pendidikan"])))
        if len(batch) >= 1000:
            cur.executemany("""INSERT INTO peserta (
                instansi, lokasi, jabatan, no, no_peserta, nama, pendidikan,
                tahun, twk, tiu, tkp, total, ket, daerah_norm, pend_norm
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", batch)
            con.commit(); batch.clear()
        if i % 100 == 0 or i == total_hal - 1:
            print(f"  Proses hal {i+1}/{total_hal} ..."); sys.stdout.flush()
    if batch:
        cur.executemany("""INSERT INTO peserta (
            instansi, lokasi, jabatan, no, no_peserta, nama, pendidikan,
            tahun, twk, tiu, tkp, total, ket, daerah_norm, pend_norm
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", batch)
        con.commit()
    cur.execute("SELECT COUNT(*) FROM peserta")
    print("Selesai! Total baris peserta:", cur.fetchone()[0])
    con.close()

# ============================================================
# PENCARIAN
# ============================================================
def cari(daerah, pendidikan, threshold=80):
    con = sqlite3.connect(DB_PATH)
    df = pd.read_sql_query("""SELECT instansi, lokasi, jabatan, no, no_peserta, nama,
        pendidikan, tahun, twk, tiu, tkp, total, ket, daerah_norm, pend_norm
        FROM peserta""", con)
    con.close()
    d_norm = norm(daerah); p_norm = norm(pendidikan)
    df["daerah_norm"] = df["daerah_norm"].fillna("").astype(str)
    df["pend_norm"] = df["pend_norm"].fillna("").astype(str)
    mask_d = df["daerah_norm"].apply(lambda x: (d_norm in x) or (fuzz.partial_ratio(d_norm, x) >= threshold))
    mask_p = df["pend_norm"].apply(lambda x: (p_norm in x) or
                                    (fuzz.token_set_ratio(p_norm, x) >= threshold) or
                                    (fuzz.partial_ratio(p_norm, x) >= threshold))
    res = df[mask_d & mask_p].copy()
    res["Total_num"] = pd.to_numeric(res["total"], errors="coerce")
    res = res.sort_values("Total_num", ascending=False)
    res = res.rename(columns={
        "instansi":"Instansi","lokasi":"Lokasi","jabatan":"Jabatan",
        "nama":"Nama","pendidikan":"Pendidikan","twk":"TWK","tiu":"TIU","tkp":"TKP",
        "total":"Total","ket":"Keterangan","no_peserta":"NoPeserta"
    })
    return res

def tampilkan_tabel(df, max_rows=50):
    if df.empty:
        print("Tidak ada peserta yang cocok.")
        return
    kolom = ["Nama","Pendidikan","TWK","TIU","TKP","Total","Keterangan","Instansi","Lokasi"]
    print(df[kolom].head(max_rows).to_string(index=False))
    if len(df) > max_rows:
        print(f"... menampilkan {max_rows} dari {len(df)} baris")

# ============================================================
# ANALISIS PELUANG
# ============================================================
def analisis_peluang(df, twk, tiu, tkp, pg_twk=65, pg_tiu=80, pg_tkp=166, pg_total=None, kuota=None):
    if pg_total is None:
        pg_total = pg_twk + pg_tiu + pg_tkp
    total_kamu = twk + tiu + tkp
    def status(skor, pg):
        return "LULUS" if skor >= pg else "TIDAK LULUS"
    def selisih(skor, pg):
        d = skor - pg
        return f"+{d}" if d >= 0 else str(d)

    print("\n" + "="*72)
    print("ANALISIS PELUANG PASSING GRADE SKD")
    print("="*72)
    print(f"Skor tryout kamu : TWK={twk}, TIU={tiu}, TKP={tkp}, Total={total_kamu}")
    print(f"Passing grade    : TWK={pg_twk}, TIU={pg_tiu}, TKP={pg_tkp}, Total={pg_total}\n")
    print("Cek per komponen:")
    print(f"  TWK   : {twk:>4} vs {pg_twk:>4} -> {status(twk,pg_twk):<12} (selisih {selisih(twk,pg_twk)})")
    print(f"  TIU   : {tiu:>4} vs {pg_tiu:>4} -> {status(tiu,pg_tiu):<12} (selisih {selisih(tiu,pg_tiu)})")
    print(f"  TKP   : {tkp:>4} vs {pg_tkp:>4} -> {status(tkp,pg_tkp):<12} (selisih {selisih(tkp,pg_tkp)})")
    print(f"  Total : {total_kamu:>4} vs {pg_total:>4} -> {status(total_kamu,pg_total):<12} (selisih {selisih(total_kamu,pg_total)})")
    semua_lolos = (twk>=pg_twk and tiu>=pg_tiu and tkp>=pg_tkp and total_kamu>=pg_total)
    print(f"\nStatus passing grade (aturan): {'MEMENUHI' if semua_lolos else 'TIDAK MEMENUHI'}")

    data = df.copy()
    for c in ["TWK","TIU","TKP","Total"]:
        data[c] = pd.to_numeric(data[c], errors="coerce")
    valid = data.dropna(subset=["Total"])
    N = len(valid)
    if N == 0:
        print("Data peserta tidak cukup untuk analisis distribusi.")
        return
    lolos_mask = (valid["TWK"]>=pg_twk) & (valid["TIU"]>=pg_tiu) & (valid["TKP"]>=pg_tkp) & (valid["Total"]>=pg_total)
    n_lolos = int(lolos_mask.sum())
    lebih_tinggi = int((valid["Total"] > total_kamu).sum())
    sama = int((valid["Total"] == total_kamu).sum())
    kurang = int((valid["Total"] < total_kamu).sum())
    ranking = lebih_tinggi + 1
    persentil = (kurang + sama/2) / N * 100
    persen_di_bawah = kurang / N * 100
    med = valid["Total"].median(); q1 = valid["Total"].quantile(0.25); q3 = valid["Total"].quantile(0.75)

    print("\n" + "-"*72)
    print("PERBANDINGAN DENGAN DATA PESERTA (hasil pencarian)")
    print("-"*72)
    print(f"Jumlah peserta di data : {N}")
    print(f"Peserta yang memenuhi passing grade di data : {n_lolos} ({n_lolos/N*100:.1f}%)")
    print(f"Distribusi Total : min={valid['Total'].min():.0f}, Q1={q1:.0f}, median={med:.0f}, Q3={q3:.0f}, max={valid['Total'].max():.0f}")
    print(f"Peserta dengan total > skormu : {lebih_tinggi}")
    print(f"Peserta dengan total = skormu : {sama}")
    print(f"Peserta dengan total < skormu : {kurang}")
    print(f"Estimasi ranking kamu : {ranking} dari {N}")
    print(f"Persentil : {persentil:.1f}% (skormu lebih tinggi dari ~{persen_di_bawah:.1f}% peserta)")

    print("\n" + "-"*72)
    print("KESIMPULAN PELUANG")
    print("-"*72)
    if semua_lolos:
        print("Peluang lolos passing grade (aturan): 100% — semua ambang terpenuhi.")
    else:
        gagal = []
        if twk < pg_twk: gagal.append(f"TWK kurang {pg_twk-twk}")
        if tiu < pg_tiu: gagal.append(f"TIU kurang {pg_tiu-tiu}")
        if tkp < pg_tkp: gagal.append(f"TKP kurang {pg_tkp-tkp}")
        if total_kamu < pg_total: gagal.append(f"Total kurang {pg_total-total_kamu}")
        print("Peluang lolos passing grade (aturan): 0% — belum memenuhi: " + ", ".join(gagal))
    print(f"Peluang kompetitif (persentil total): {persentil:.1f}% — skormu di atas ~{persen_di_bawah:.1f}% peserta.")
    if kuota:
        if ranking <= kuota:
            print(f"Estimasi ranking {ranking} <= kuota {kuota}: berpeluang masuk kuota formasi.")
        else:
            print(f"Estimasi ranking {ranking} > kuota {kuota}: belum masuk estimasi kuota.")
    else:
        print("Kuota formasi tidak diberikan; estimasi ranking tetap sebagai gambaran kompetisi.")

# ============================================================
# MODE INTERAKTIF (python skd.py)
# ============================================================
def mode_interaktif():
    tampilkan_banner()
    if not os.path.exists(DB_PATH):
        print("Database belum ada, membangun dari PDF (sekali saja)...\n")
        build_db()
        print()

    daerah = input("Daerah      : ").strip()
    pendidikan = input("Pendidikan  : ").strip()

    print(f"\n=== Pencarian ===\nDaerah     : {daerah}\nPendidikan : {pendidikan}\n")
    df = cari(daerah, pendidikan)
    print(f"Ditemukan {len(df)} peserta:\n")
    tampilkan_tabel(df)

    # === Tanya mau analisis nilai atau tidak ===
    jawab = input("\nIngin analisis nilai SKD kamu? (Y/N): ").strip().lower()
    if jawab in ("y", "ya", "yes"):
        try:
            twk = int(input("Skor tryout TWK : "))
            tiu = int(input("Skor tryout TIU : "))
            tkp = int(input("Skor tryout TKP : "))
            q = input("Kuota formasi (opsional, Enter jika tidak tahu): ").strip()
            kuota = int(q) if q else None
        except ValueError:
            print("Input skor harus angka."); sys.exit(1)
        analisis_peluang(df, twk, tiu, tkp, kuota=kuota)
    else:
        print("Oke, analisis nilai dilewati.")

# ============================================================
# MAIN
# ============================================================
if __name__ == "__main__":
    # subcommand non-interaktif tetap didukung
    if len(sys.argv) > 1 and sys.argv[1] == "build":
        build_db(); sys.exit()

    if len(sys.argv) >= 4 and sys.argv[1] == "cari":
        daerah = sys.argv[2]; pendidikan = sys.argv[3]; rest = sys.argv[4:]
        if not os.path.exists(DB_PATH):
            print("Database belum ada, membangun dari PDF...")
            build_db()
        print(f"\n=== Pencarian ===\nDaerah     : {daerah}\nPendidikan : {pendidikan}\n")
        df = cari(daerah, pendidikan)
        print(f"Ditemukan {len(df)} peserta:\n")
        tampilkan_tabel(df)
        if len(rest) >= 3:
            twk, tiu, tkp = map(int, rest[:3])
            kuota = int(rest[3]) if len(rest) >= 4 else None
            analisis_peluang(df, twk, tiu, tkp, kuota=kuota)
        sys.exit()

    # default: interaktif dengan banner
    mode_interaktif()
