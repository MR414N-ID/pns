import sys
import re
import sqlite3
import unicodedata
import os

import fitz
from rapidfuzz import fuzz
import pandas as pd


# ============================================================
# LANOX SKD INTELLIGENCE SYSTEM
# ============================================================

PDF_PATH = "kemenag.pdf"
DB_PATH = "skd.db"


# ============================================================
# WARNA TERMINAL
# ============================================================

class C:
    RESET = "\033[0m"
    BOLD = "\033[1m"
    RED = "\033[91m"
    GREEN = "\033[92m"
    YELLOW = "\033[93m"
    BLUE = "\033[94m"
    MAGENTA = "\033[95m"
    CYAN = "\033[96m"
    WHITE = "\033[97m"
    GRAY = "\033[90m"


def clear():
    os.system("clear")


def info(teks):
    print(f"{C.CYAN}[INFO]{C.RESET} {teks}")


def sukses(teks):
    print(f"{C.GREEN}[OK]{C.RESET} {teks}")


def warning(teks):
    print(f"{C.YELLOW}[!]{C.RESET} {teks}")


def error(teks):
    print(f"{C.RED}[ERROR]{C.RESET} {teks}")


# ============================================================
# NORMALISASI
# ============================================================

ALIAS = {
    "pai": "pendidikan agama islam",
    "pend agama islam": "pendidikan agama islam",
    "s1": "s1",
    "s-1": "s1",
    "s.1": "s1",
    "sarjana": "s1",
}


def norm(s: str) -> str:
    if not s:
        return ""
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode()
    s = s.lower()
    s = re.sub(r"\bs[\-\.\s]?1\b", "s1", s)
    s = re.sub(r"[^a-z0-9\s]", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    for k, v in ALIAS.items():
        if k in s:
            s = s.replace(k, v)
    return s


# ============================================================
# BANNER
# ============================================================

BANNER = r"""
██╗      █████╗ ███╗   ██╗ ██████╗ ██╗  ██╗
██║     ██╔══██╗████╗  ██║██╔═══██╗╚██╗██╔╝
██║     ███████║██╔██╗ ██║██║   ██║ ╚███╔╝
██║     ██╔══██║██║╚██╗██║██║   ██║ ██╔██╗
███████╗██║  ██║██║ ╚████║╚██████╔╝██╔╝ ██╗
╚══════╝╚═╝  ╚═╝╚═╝  ╚═══╝ ╚═════╝ ╚═╝  ╚═╝
"""


def tampilkan_banner():
    print(C.CYAN + C.BOLD + BANNER + C.RESET)
    print(f"{C.YELLOW}          SKD INTELLIGENCE SYSTEM{C.RESET}")
    print(f"{C.WHITE}       Seleksi Kompetensi Dasar CPNS{C.RESET}")
    print(C.GRAY + "━" * 60 + C.RESET)
    print(f"{C.GREEN}       DATABASE PESERTA | ANALISIS | RANKING{C.RESET}")
    print(C.GRAY + "━" * 60 + C.RESET)


# ============================================================
# PARSE HEADER PDF
# ============================================================

def parse_syarat_pendidikan(lines):

    start = None
    for i, ln in enumerate(lines[:40]):
        if re.match(r"^Pendidikan\b", ln, re.I):
            start = i
            break

    if start is None:
        return None

    m = re.match(r"^Pendidikan\s*:?\s*(.*)$", lines[start], re.I)
    parts = []
    if m and m.group(1).strip():
        parts.append(m.group(1).strip())

    stop_labels = (
        r"^(Halaman|No\b|Jabatan\s*Formasi|"
        r"Lokasi\s*Formasi|Instansi|Jenis\s*Formasi)\b"
    )

    for nxt in lines[start + 1:start + 30]:
        if re.match(stop_labels, nxt, re.I):
            break
        if re.fullmatch(r"\d+", nxt):
            break
        if re.fullmatch(r"[:;\-–—.,\s]*", nxt):
            continue
        if not nxt.strip():
            break
        parts.append(nxt)

    if not parts:
        return None

    return " ".join(parts)


def split_syarat(text):
    if not text:
        return []
    parts = text.split("/")
    result = []
    for p in parts:
        p = p.strip()
        p = re.sub(r"^\(\d+\)\s*", "", p).strip()
        p = re.sub(r"\s+", " ", p)
        if p and len(p) > 3:
            result.append(p)
    return result


def parse_header(text, state):

    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]

    label_re = (
        r"^(Instansi|Jabatan\s*Formasi|Lokasi\s*Formasi|"
        r"Jenis\s*Formasi|Pendidikan|Halaman)\b"
    )

    def ambil(label):

        pola = rf"^{label}\s*:?\s*(.*)$"

        for i, ln in enumerate(lines):

            m = re.match(pola, ln, re.I)
            if not m:
                continue

            same = m.group(1).strip()
            if same:
                same = re.sub(r"^\d+\s*[-–]?\s*", "", same).strip()
                same = re.sub(r"\s+\d+$", "", same).strip()
                if same:
                    return same

            vals = []
            skip_code = False

            for nxt in lines[i + 1:i + 12]:

                if re.match(label_re, nxt, re.I):
                    break
                if nxt in (":", "-", "–", "—"):
                    continue
                if not skip_code and (
                    re.fullmatch(r"\d+", nxt)
                    or re.fullmatch(r"JF\d+", nxt, re.I)
                ):
                    skip_code = True
                    continue
                if re.fullmatch(r"\d+", nxt):
                    break

                vals.append(nxt)

            if vals:
                return " ".join(vals).strip()

        return None

    inst = ambil(r"Instansi")
    lok = ambil(r"Lokasi\s*Formasi")
    jab = ambil(r"Jabatan\s*Formasi")

    if inst:
        state["instansi"] = inst
    if lok:
        state["lokasi"] = lok
    if jab:
        state["jabatan"] = jab

    syarat = parse_syarat_pendidikan(lines)
    if syarat:
        state["syarat_pendidikan"] = syarat


# ============================================================
# PEMBERSIHAN DATA
# ============================================================

def bersih(x):
    return re.sub(r"\s+", " ", str(x)).strip() if x is not None else ""


# ============================================================
# EKSTRAKSI TABEL PDF
# ============================================================

def ekstrak_baris(page):

    hasil = []

    try:
        tables = page.find_tables()
    except Exception:
        tables = []

    for t in tables:

        rows = t.extract()
        prev = None

        for r in rows:

            if not r:
                continue

            r = [bersih(c) for c in r]
            gabung = " ".join(r).lower()

            if "laporan digenerate" in gabung or "panitia seleksi nasional" in gabung:
                continue

            if len(r) >= 4 and (
                r[0].lower() == "no"
                or "no peserta" in " ".join(r[:3]).lower()
            ):
                continue

            ada_nopes = any(re.fullmatch(r"\d{15,20}", c) for c in r)

            if ada_nopes:

                idx = next(
                    i for i, c in enumerate(r)
                    if re.fullmatch(r"\d{15,20}", c)
                )

                no_peserta = r[idx]
                no = r[idx - 1] if idx - 1 >= 0 else ""
                nama = r[idx + 1] if idx + 1 < len(r) else ""
                pend = r[idx + 2] if idx + 2 < len(r) else ""
                tahun = r[idx + 3] if idx + 3 < len(r) else ""
                twk = r[idx + 4] if idx + 4 < len(r) else ""
                tiu = r[idx + 5] if idx + 5 < len(r) else ""
                tkp = r[idx + 6] if idx + 6 < len(r) else ""
                total = r[idx + 7] if idx + 7 < len(r) else ""
                ket = r[idx + 8] if idx + 8 < len(r) else ""

                row = dict(
                    no=no,
                    no_peserta=no_peserta,
                    nama=nama,
                    pendidikan=pend,
                    tahun=tahun,
                    twk=twk,
                    tiu=tiu,
                    tkp=tkp,
                    total=total,
                    ket=ket
                )

                hasil.append(row)
                prev = row

            elif prev is not None and any(r):

                tambahan = " ".join(c for c in r if c)

                if (
                    tambahan
                    and not re.fullmatch(r"[\d\s]+", tambahan)
                    and len(tambahan) < 120
                ):
                    prev["pendidikan"] = (
                        prev["pendidikan"] + " " + tambahan
                    ).strip()

    return hasil


# ============================================================
# CEK KONDISI DATABASE
# ============================================================

def check_db():
    if not os.path.exists(DB_PATH):
        return "missing"

    try:
        con = sqlite3.connect(DB_PATH)

        try:
            total = con.execute("SELECT COUNT(*) FROM peserta").fetchone()[0]
        except sqlite3.OperationalError:
            con.close()
            return "missing"

        if total == 0:
            con.close()
            return "missing"

        non_empty = con.execute(
            "SELECT COUNT(*) FROM peserta "
            "WHERE TRIM(COALESCE(daerah_norm,'')) != ''"
        ).fetchone()[0]

        if non_empty == 0:
            con.close()
            return "no_daerah"

        try:
            total_formasi = con.execute("SELECT COUNT(*) FROM formasi").fetchone()[0]
        except sqlite3.OperationalError:
            con.close()
            return "no_formasi"

        if total_formasi == 0:
            con.close()
            return "no_formasi"

        con.close()
        return "ok"

    except Exception:
        return "missing"


# ============================================================
# BUILD DATABASE (penuh)
# ============================================================

def build_db():

    if not os.path.exists(PDF_PATH):
        error(f"File PDF tidak ditemukan: {PDF_PATH}")
        return

    con = sqlite3.connect(DB_PATH)
    cur = con.cursor()

    cur.execute("DROP TABLE IF EXISTS peserta")
    cur.execute("DROP TABLE IF EXISTS formasi")

    cur.execute("""
        CREATE TABLE peserta (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            instansi TEXT,
            lokasi TEXT,
            jabatan TEXT,
            no INTEGER,
            no_peserta TEXT,
            nama TEXT,
            pendidikan TEXT,
            tahun TEXT,
            twk TEXT,
            tiu TEXT,
            tkp TEXT,
            total TEXT,
            ket TEXT,
            daerah_norm TEXT,
            pend_norm TEXT
        )
    """)

    cur.execute("""
        CREATE TABLE formasi (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            instansi TEXT,
            lokasi TEXT,
            jabatan TEXT,
            syarat_pendidikan TEXT,
            syarat_list TEXT,
            syarat_norm TEXT,
            UNIQUE(instansi, lokasi, jabatan)
        )
    """)

    cur.execute("CREATE INDEX idx_peserta_daerah ON peserta(daerah_norm)")
    cur.execute("CREATE INDEX idx_peserta_pend ON peserta(pend_norm)")
    cur.execute("CREATE INDEX idx_peserta_formasi ON peserta(instansi, lokasi, jabatan)")
    cur.execute("CREATE INDEX idx_formasi_jabatan ON formasi(jabatan)")

    try:

        doc = fitz.open(PDF_PATH)
        total_hal = len(doc)

        print(f"\n{C.CYAN}Total halaman PDF: {total_hal}{C.RESET}")

        state = {
            "instansi": "",
            "lokasi": "",
            "jabatan": "",
            "syarat_pendidikan": ""
        }

        batch = []
        last_formasi_key = None

        for i, page in enumerate(doc):

            text = page.get_text("text")
            parse_header(text, state)

            current_key = (state["instansi"], state["lokasi"], state["jabatan"])

            if current_key != last_formasi_key and state["syarat_pendidikan"]:

                syarat_list = split_syarat(state["syarat_pendidikan"])

                if syarat_list:
                    syarat_str = " | ".join(syarat_list)
                    syarat_norm = "\n".join(norm(s) for s in syarat_list)

                    cur.execute("""
                        INSERT OR REPLACE INTO formasi
                        (instansi, lokasi, jabatan,
                         syarat_pendidikan, syarat_list, syarat_norm)
                        VALUES (?, ?, ?, ?, ?, ?)
                    """, (
                        state["instansi"],
                        state["lokasi"],
                        state["jabatan"],
                        state["syarat_pendidikan"],
                        syarat_str,
                        syarat_norm
                    ))

                last_formasi_key = current_key

            for b in ekstrak_baris(page):

                daerah_gabung = (
                    f"{state['instansi']} "
                    f"{state['lokasi']} "
                    f"{state['jabatan']}"
                )

                batch.append((
                    state["instansi"],
                    state["lokasi"],
                    state["jabatan"],
                    b["no"],
                    b["no_peserta"],
                    b["nama"],
                    b["pendidikan"],
                    b["tahun"],
                    b["twk"],
                    b["tiu"],
                    b["tkp"],
                    b["total"],
                    b["ket"],
                    norm(daerah_gabung),
                    norm(b["pendidikan"])
                ))

            if len(batch) >= 1000:
                cur.executemany("""
                    INSERT INTO peserta (
                        instansi, lokasi, jabatan, no,
                        no_peserta, nama, pendidikan,
                        tahun, twk, tiu, tkp, total,
                        ket, daerah_norm, pend_norm
                    )
                    VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """, batch)
                con.commit()
                batch.clear()

            if i % 20 == 0 or i == total_hal - 1:
                persen = (i + 1) / total_hal * 100
                print(
                    f"\r{C.GREEN}Memproses PDF: "
                    f"{i+1}/{total_hal} ({persen:.1f}%){C.RESET}",
                    end="", flush=True
                )

        if batch:
            cur.executemany("""
                INSERT INTO peserta (
                    instansi, lokasi, jabatan, no,
                    no_peserta, nama, pendidikan,
                    tahun, twk, tiu, tkp, total,
                    ket, daerah_norm, pend_norm
                )
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """, batch)
            con.commit()

        cur.execute("SELECT COUNT(*) FROM peserta")
        jumlah = cur.fetchone()[0]

        cur.execute("SELECT COUNT(*) FROM formasi")
        jumlah_formasi = cur.fetchone()[0]

        print()
        sukses(f"Database selesai! Total peserta: {jumlah}, formasi: {jumlah_formasi}")

        doc.close()

    except Exception as e:
        con.rollback()
        error(f"Gagal membangun database: {e}")

    finally:
        con.close()


# ============================================================
# MIGRASI CEPAT: hanya tambah tabel `formasi`
# ============================================================

def migrate_formasi_only():

    if not os.path.exists(PDF_PATH):
        error(f"File PDF tidak ditemukan: {PDF_PATH}")
        return

    con = sqlite3.connect(DB_PATH)
    cur = con.cursor()

    cur.execute("DROP TABLE IF EXISTS formasi")

    cur.execute("""
        CREATE TABLE formasi (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            instansi TEXT,
            lokasi TEXT,
            jabatan TEXT,
            syarat_pendidikan TEXT,
            syarat_list TEXT,
            syarat_norm TEXT,
            UNIQUE(instansi, lokasi, jabatan)
        )
    """)

    cur.execute("CREATE INDEX IF NOT EXISTS idx_peserta_formasi ON peserta(instansi, lokasi, jabatan)")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_formasi_jabatan ON formasi(jabatan)")

    try:
        doc = fitz.open(PDF_PATH)
        total_hal = len(doc)

        print(f"\n{C.CYAN}Memindai {total_hal} halaman untuk syarat pendidikan (mode cepat)...{C.RESET}")

        state = {
            "instansi": "",
            "lokasi": "",
            "jabatan": "",
            "syarat_pendidikan": ""
        }

        last_key = None

        for i, page in enumerate(doc):

            text = page.get_text("text")
            parse_header(text, state)

            current_key = (state["instansi"], state["lokasi"], state["jabatan"])

            if current_key != last_key and state["syarat_pendidikan"]:

                syarat_list = split_syarat(state["syarat_pendidikan"])

                if syarat_list:
                    syarat_str = " | ".join(syarat_list)
                    syarat_norm = "\n".join(norm(s) for s in syarat_list)

                    cur.execute("""
                        INSERT OR REPLACE INTO formasi
                        (instansi, lokasi, jabatan,
                         syarat_pendidikan, syarat_list, syarat_norm)
                        VALUES (?, ?, ?, ?, ?, ?)
                    """, (
                        state["instansi"],
                        state["lokasi"],
                        state["jabatan"],
                        state["syarat_pendidikan"],
                        syarat_str,
                        syarat_norm
                    ))

                last_key = current_key

            if i % 500 == 0 or i == total_hal - 1:
                persen = (i + 1) / total_hal * 100
                print(
                    f"\r{C.GREEN}Scan header: {i+1}/{total_hal} ({persen:.1f}%){C.RESET}",
                    end="", flush=True
                )

        con.commit()
        doc.close()

        cur.execute("SELECT COUNT(*) FROM formasi")
        total_formasi = cur.fetchone()[0]

        print()
        sukses(f"Tabel formasi selesai. Total formasi: {total_formasi}")

    except Exception as e:
        con.rollback()
        error(f"Gagal migrasi formasi: {e}")

    finally:
        con.close()


# ============================================================
# CEK KECOCOKAN SYARAT PENDIDIKAN
# ============================================================

def is_syarat_terpenuhi(user_pend_norm, syarat_norm):

    if not syarat_norm or not user_pend_norm:
        return False

    syarat_items = [s.strip() for s in str(syarat_norm).split("\n") if s.strip()]

    for s in syarat_items:
        if user_pend_norm in s or s in user_pend_norm:
            return True
        if fuzz.partial_ratio(user_pend_norm, s) >= 90:
            return True
        if fuzz.token_set_ratio(user_pend_norm, s) >= 85:
            return True

    return False


# ============================================================
# PENCARIAN PESERTA (fallback)
# ============================================================

def cari(daerah, pendidikan, threshold=80):

    d_norm = norm(daerah)
    p_norm = norm(pendidikan)

    if not d_norm or not p_norm:
        warning("Daerah dan pendidikan wajib diisi.")
        return pd.DataFrame()

    tokens = [t for t in d_norm.split() if len(t) >= 3]
    token = max(tokens, key=len) if tokens else ""

    con = sqlite3.connect(DB_PATH)

    try:
        if token:
            df = pd.read_sql_query("""
                SELECT instansi, lokasi, jabatan, no,
                no_peserta, nama, pendidikan, tahun,
                twk, tiu, tkp, total, ket,
                daerah_norm, pend_norm
                FROM peserta
                WHERE daerah_norm LIKE ?
            """, con, params=[f"%{token}%"])
        else:
            df = pd.DataFrame()

        if df.empty:
            df = pd.read_sql_query("""
                SELECT instansi, lokasi, jabatan, no,
                no_peserta, nama, pendidikan, tahun,
                twk, tiu, tkp, total, ket,
                daerah_norm, pend_norm
                FROM peserta
            """, con)

    finally:
        con.close()

    if df.empty:
        return pd.DataFrame()

    df["daerah_norm"] = df["daerah_norm"].fillna("").astype(str)
    df["pend_norm"] = df["pend_norm"].fillna("").astype(str)

    mask_d = pd.Series(
        [
            bool(
                d_norm in x
                or fuzz.partial_ratio(d_norm, x) >= threshold
            )
            for x in df["daerah_norm"]
        ],
        index=df.index,
        dtype=bool
    )

    mask_p = pd.Series(
        [
            bool(
                p_norm in x
                or fuzz.token_set_ratio(p_norm, x) >= threshold
                or fuzz.partial_ratio(p_norm, x) >= threshold
            )
            for x in df["pend_norm"]
        ],
        index=df.index,
        dtype=bool
    )

    res = df.loc[mask_d & mask_p].copy()
    res["Total_num"] = pd.to_numeric(res["total"], errors="coerce")
    res = res.sort_values(["jabatan", "lokasi", "Total_num"], ascending=[True, True, False])

    res = res.rename(columns={
        "instansi": "Instansi",
        "lokasi": "Lokasi",
        "jabatan": "Jabatan",
        "nama": "Nama",
        "pendidikan": "Pendidikan",
        "twk": "TWK",
        "tiu": "TIU",
        "tkp": "TKP",
        "total": "Total",
        "ket": "Keterangan",
        "no_peserta": "NoPeserta"
    })

    return res


# ============================================================
# PENCARIAN FORMASI
# ============================================================

def cari_formasi(daerah=None, keyword_formasi=None, threshold=80):

    con = sqlite3.connect(DB_PATH)

    try:
        df = pd.read_sql_query("SELECT * FROM formasi", con)
    finally:
        con.close()

    if df.empty:
        return df

    if daerah:
        d_norm = norm(daerah)

        def match_d(row):
            inst_n = norm(row["instansi"])
            lok_n = norm(row["lokasi"])
            return (
                d_norm in inst_n
                or d_norm in lok_n
                or fuzz.partial_ratio(d_norm, inst_n) >= threshold
                or fuzz.partial_ratio(d_norm, lok_n) >= threshold
            )

        df = df[df.apply(match_d, axis=1)]

    if keyword_formasi:
        f_norm = norm(keyword_formasi)

        def match_f(jabatan):
            j_norm = norm(jabatan)
            return (
                f_norm in j_norm
                or fuzz.token_set_ratio(f_norm, j_norm) >= 75
            )

        df = df[df["jabatan"].apply(match_f)]

    return df.reset_index(drop=True)


# ============================================================
# AMBIL PESERTA DARI DAFTAR FORMASI
# ============================================================

def cari_peserta_by_formasi(df_formasi):

    if df_formasi.empty:
        return pd.DataFrame()

    keys = df_formasi[["instansi", "lokasi", "jabatan"]].drop_duplicates().values.tolist()

    if not keys:
        return pd.DataFrame()

    con = sqlite3.connect(DB_PATH)

    try:
        or_parts = []
        params = []

        for inst, lok, jab in keys:
            or_parts.append("(instansi = ? AND lokasi = ? AND jabatan = ?)")
            params.extend([inst, lok, jab])

        sql = f"""
            SELECT instansi, lokasi, jabatan, no,
            no_peserta, nama, pendidikan, tahun,
            twk, tiu, tkp, total, ket,
            daerah_norm, pend_norm
            FROM peserta
            WHERE {" OR ".join(or_parts)}
        """

        df = pd.read_sql_query(sql, con, params=params)

    finally:
        con.close()

    if df.empty:
        return df

    df["Total_num"] = pd.to_numeric(df["total"], errors="coerce")
    df = df.sort_values(["jabatan", "Total_num"], ascending=[True, False])

    df = df.rename(columns={
        "instansi": "Instansi",
        "lokasi": "Lokasi",
        "jabatan": "Jabatan",
        "nama": "Nama",
        "pendidikan": "Pendidikan",
        "twk": "TWK",
        "tiu": "TIU",
        "tkp": "TKP",
        "total": "Total",
        "ket": "Keterangan",
        "no_peserta": "NoPeserta"
    })

    return df


# ============================================================
# STATISTIK PER FORMASI
# ============================================================

def get_formasi_stats(df_formasi):

    df_peserta = cari_peserta_by_formasi(df_formasi)

    if df_peserta.empty:
        return pd.DataFrame()

    for c in ["TWK", "TIU", "TKP", "Total"]:
        df_peserta[c] = pd.to_numeric(df_peserta[c], errors="coerce")

    df_peserta["lulus_pg"] = (
        (df_peserta["TWK"] >= 65)
        & (df_peserta["TIU"] >= 80)
        & (df_peserta["TKP"] >= 166)
        & (df_peserta["Total"] >= 311)
    )

    stats = df_peserta.groupby(["Instansi", "Lokasi", "Jabatan"]).agg(
        jumlah=("Total", "size"),
        lulus_pg=("lulus_pg", "sum"),
        max_total=("Total", "max"),
        min_total=("Total", "min"),
    ).reset_index()

    stats.columns = [
        "instansi", "lokasi", "jabatan",
        "jumlah", "lulus_pg", "max_total", "min_total"
    ]

    return stats


# ============================================================
# UTIL POTONG TEKS
# ============================================================

def potong(s, n):
    s = str(s)
    return s if len(s) <= n else s[: n - 1] + "…"


# ============================================================
# TAMPILKAN TABEL PESERTA
# ============================================================

def tampilkan_tabel(df, max_rows=50):

    if df.empty:
        error("Tidak ada peserta yang cocok.")
        return

    print(f"\n{C.CYAN}{C.BOLD}HASIL PENCARIAN PESERTA{C.RESET}")
    print(C.GRAY + "━" * 110 + C.RESET)

    header = (
        f"{'No':>3} | {'Nama':<22} | {'TWK':>3} | {'TIU':>3} | {'TKP':>3} | "
        f"{'Total':>5} | {'Ket':<4} | {'Pendidikan':<22} | "
        f"{'Jabatan':<22} | {'Lokasi':<22}"
    )
    print(C.BOLD + header + C.RESET)
    print(C.GRAY + "-" * 110 + C.RESET)

    for i, (_, row) in enumerate(df.head(max_rows).iterrows(), 1):
        print(
            f"{i:>3} | "
            f"{potong(row['Nama'], 22):<22} | "
            f"{str(row['TWK']):>3} | "
            f"{str(row['TIU']):>3} | "
            f"{str(row['TKP']):>3} | "
            f"{str(row['Total']):>5} | "
            f"{potong(row['Keterangan'], 4):<4} | "
            f"{potong(row['Pendidikan'], 22):<22} | "
            f"{potong(row['Jabatan'], 22):<22} | "
            f"{potong(row['Lokasi'], 22):<22}"
        )

    print(C.GRAY + "━" * 110 + C.RESET)
    print(f"{C.GREEN}Total ditemukan: {len(df)} peserta{C.RESET}")

    if len(df) > max_rows:
        warning(f"Menampilkan {max_rows} dari {len(df)} peserta.")


# ============================================================
# TAMPILKAN FORMASI (Menu 1)
# ============================================================

def tampilkan_formasi(df_formasi, user_pendidikan=None, max_formasi=20):

    print(f"\n{C.CYAN}{C.BOLD}FORMASI YANG COCOK{C.RESET}")
    print(C.GRAY + "━" * 70 + C.RESET)

    total = len(df_formasi)

    print(f"{C.GREEN}{C.BOLD}Total formasi ditemukan: {total}{C.RESET}")
    print(C.GRAY + "━" * 70 + C.RESET)

    for idx, (_, row) in enumerate(df_formasi.head(max_formasi).iterrows(), 1):

        print(
            f"\n{C.BOLD}{C.CYAN}[FORMASI {idx}]{C.RESET} "
            f"{C.YELLOW}{row['jabatan']}{C.RESET}"
        )
        print(f"    Instansi : {row['instansi']}")
        print(f"    Lokasi   : {row['lokasi']}")

        syarat_list = (
            row["syarat_list"].split(" | ")
            if row.get("syarat_list")
            else []
        )

        if syarat_list:
            print(f"    Syarat Pendidikan:")
            for s in syarat_list[:30]:
                print(f"      • {s}")
            if len(syarat_list) > 30:
                print(f"      ... dan {len(syarat_list) - 30} lainnya")

        status = row.get("Status", "")
        if user_pendidikan and status:
            warna = C.GREEN if status == "TERPENUHI" else C.RED
            print(
                f"    Status Pendidikan Anda ({user_pendidikan}): "
                f"{warna}{status}{C.RESET}"
            )

    if total > max_formasi:
        warning(f"Menampilkan {max_formasi} dari {total} formasi.")

    print(C.GRAY + "━" * 70 + C.RESET)
    print(f"{C.GREEN}{C.BOLD}Total formasi ditemukan: {total}{C.RESET}")


# ============================================================
# TAMPILKAN FORMASI LENGKAP (Menu 2)
# ============================================================

def tampilkan_formasi_lengkap(df_formasi, max_formasi=30):

    print(f"\n{C.CYAN}{C.BOLD}HASIL LACAK FORMASI{C.RESET}")
    print(C.GRAY + "━" * 70 + C.RESET)

    total = len(df_formasi)

    print(f"{C.GREEN}{C.BOLD}Total formasi ditemukan: {total}{C.RESET}")
    print(C.GRAY + "━" * 70 + C.RESET)

    for idx, (_, row) in enumerate(df_formasi.head(max_formasi).iterrows(), 1):

        print(
            f"\n{C.BOLD}{C.CYAN}[FORMASI {idx}]{C.RESET} "
            f"{C.YELLOW}{row['jabatan']}{C.RESET}"
        )
        print(f"    Instansi : {row['instansi']}")
        print(f"    Lokasi   : {row['lokasi']}")

        syarat_list = (
            row["syarat_list"].split(" | ")
            if row.get("syarat_list")
            else []
        )

        if syarat_list:
            print(f"    Syarat Pendidikan:")
            for s in syarat_list[:10]:
                print(f"      • {s}")
            if len(syarat_list) > 10:
                print(f"      ... dan {len(syarat_list) - 10} lainnya")

        jumlah = int(row.get("jumlah", 0) or 0)
        lulus = int(row.get("lulus_pg", 0) or 0)
        persen = (lulus / jumlah * 100) if jumlah else 0

        print(
            f"    Peserta  : {jumlah} "
            f"(Lulus PG: {lulus} / {persen:.1f}%)"
        )

        mx = row.get("max_total")
        mn = row.get("min_total")

        if pd.notna(mx):
            print(
                f"    Total    : max {int(mx)}, "
                f"min {int(mn) if pd.notna(mn) else '-'}"
            )

    if total > max_formasi:
        warning(f"Menampilkan {max_formasi} dari {total} formasi.")

    print(C.GRAY + "━" * 70 + C.RESET)
    print(f"{C.GREEN}{C.BOLD}Total formasi ditemukan: {total}{C.RESET}")


# ============================================================
# ANALISIS PELUANG
# ============================================================

def analisis_peluang(
    df,
    twk,
    tiu,
    tkp,
    pg_twk=65,
    pg_tiu=80,
    pg_tkp=166,
    pg_total=None,
    kuota=None
):

    if pg_total is None:
        pg_total = pg_twk + pg_tiu + pg_tkp

    total_kamu = twk + tiu + tkp

    def status(skor, pg):
        return "LULUS" if skor >= pg else "TIDAK LULUS"

    def selisih(skor, pg):
        d = skor - pg
        return f"+{d}" if d >= 0 else str(d)

    print("\n" + C.CYAN + "=" * 72 + C.RESET)
    print(f"{C.BOLD}{C.YELLOW}ANALISIS PELUANG PASSING GRADE SKD{C.RESET}")
    print(C.CYAN + "=" * 72 + C.RESET)

    print(f"Skor kamu : TWK={twk}, TIU={tiu}, TKP={tkp}, Total={total_kamu}")
    print(f"Passing grade : TWK={pg_twk}, TIU={pg_tiu}, TKP={pg_tkp}, Total={pg_total}\n")

    print(C.BOLD + "CEK KOMPONEN:" + C.RESET)

    komponen = [
        ("TWK", twk, pg_twk),
        ("TIU", tiu, pg_tiu),
        ("TKP", tkp, pg_tkp),
        ("Total", total_kamu, pg_total)
    ]

    for nama, skor, pg in komponen:
        warna = C.GREEN if skor >= pg else C.RED
        print(
            f"{nama:<8}: {skor:>4} vs {pg:>4} "
            f"-> {warna}{status(skor, pg)}{C.RESET} "
            f"(selisih {selisih(skor, pg)})"
        )

    semua_lolos = all(skor >= pg for _, skor, pg in komponen)

    print(
        f"\nStatus passing grade: "
        f"{C.GREEN if semua_lolos else C.RED}"
        f"{'MEMENUHI' if semua_lolos else 'TIDAK MEMENUHI'}"
        f"{C.RESET}"
    )

    data = df.copy()

    for c in ["TWK", "TIU", "TKP", "Total"]:
        data[c] = pd.to_numeric(data[c], errors="coerce")

    valid = data.dropna(subset=["Total", "TWK", "TIU", "TKP"])
    N = len(valid)

    if N == 0:
        warning("Data peserta tidak cukup untuk analisis distribusi.")
        return

    lolos_mask = (
        (valid["TWK"] >= pg_twk)
        & (valid["TIU"] >= pg_tiu)
        & (valid["TKP"] >= pg_tkp)
        & (valid["Total"] >= pg_total)
    )

    n_lolos = int(lolos_mask.sum())
    lebih_tinggi = int((valid["Total"] > total_kamu).sum())
    sama = int((valid["Total"] == total_kamu).sum())
    kurang = int((valid["Total"] < total_kamu).sum())

    ranking = lebih_tinggi + 1
    persentil = (kurang + sama / 2) / N * 100
    persen_di_bawah = kurang / N * 100

    med = valid["Total"].median()
    q1 = valid["Total"].quantile(0.25)
    q3 = valid["Total"].quantile(0.75)

    print("\n" + C.CYAN + "-" * 72 + C.RESET)
    print(C.BOLD + "PERBANDINGAN DATA PESERTA" + C.RESET)
    print(C.CYAN + "-" * 72 + C.RESET)

    print(f"Jumlah peserta: {N}")
    print(f"Memenuhi passing grade: {n_lolos} ({n_lolos/N*100:.1f}%)")
    print(
        f"Distribusi total: min={valid['Total'].min():.0f}, "
        f"Q1={q1:.0f}, median={med:.0f}, "
        f"Q3={q3:.0f}, max={valid['Total'].max():.0f}"
    )
    print(f"Total lebih tinggi dari kamu: {lebih_tinggi}")
    print(f"Total sama: {sama}")
    print(f"Total lebih rendah: {kurang}")

    print(f"\n{C.YELLOW}Estimasi ranking: {ranking} dari {N}{C.RESET}")
    print(f"Persentil: {persentil:.1f}%")

    print("\n" + C.CYAN + "-" * 72 + C.RESET)
    print(C.BOLD + "KESIMPULAN PELUANG" + C.RESET)
    print(C.CYAN + "-" * 72 + C.RESET)

    if semua_lolos:
        sukses("Semua ambang passing grade terpenuhi.")
    else:
        gagal = []
        if twk < pg_twk:
            gagal.append(f"TWK kurang {pg_twk-twk}")
        if tiu < pg_tiu:
            gagal.append(f"TIU kurang {pg_tiu-tiu}")
        if tkp < pg_tkp:
            gagal.append(f"TKP kurang {pg_tkp-tkp}")
        if total_kamu < pg_total:
            gagal.append(f"Total kurang {pg_total-total_kamu}")
        error("Belum memenuhi: " + ", ".join(gagal))

    print(f"Persentase peserta dengan total lebih rendah: {persen_di_bawah:.1f}%")

    if kuota is not None:
        if ranking <= kuota:
            sukses(f"Ranking {ranking} berada dalam kuota {kuota}.")
        else:
            warning(f"Ranking {ranking} berada di luar kuota {kuota}.")
    else:
        info("Kuota tidak diberikan; ranking hanya gambaran kompetisi.")

    warning("Analisis ini bukan jaminan kelulusan seleksi resmi.")


# ============================================================
# MENU 1: CARI PESERTA & ANALISIS SKD
# ============================================================

def menu_cari_peserta():

    print(f"\n{C.CYAN}{C.BOLD}MENU 1: CARI PESERTA & ANALISIS SKD{C.RESET}")
    print(C.GRAY + "━" * 60 + C.RESET)

    daerah = input(f"{C.YELLOW}Daerah      : {C.RESET}").strip()
    pendidikan = input(f"{C.YELLOW}Pendidikan  : {C.RESET}").strip()
    formasi = input(f"{C.YELLOW}Formasi     : {C.RESET}").strip()

    if not daerah or not pendidikan:
        warning("Daerah dan pendidikan wajib diisi.")
        return

    print(f"\n{C.CYAN}Memulai pencarian...{C.RESET}")

    if formasi:

        df_formasi = cari_formasi(daerah, formasi)

        if df_formasi.empty:
            error(f"Tidak ada formasi '{formasi}' di {daerah}.")
            return

        p_norm = norm(pendidikan)

        df_formasi["Status"] = df_formasi["syarat_norm"].apply(
            lambda x: "TERPENUHI"
            if is_syarat_terpenuhi(p_norm, x)
            else "TIDAK TERPENUHI"
        )

        print(
            f"{C.GREEN}Ditemukan {len(df_formasi)} formasi cocok "
            f"untuk keyword '{formasi}'.{C.RESET}"
        )

        tampilkan_formasi(df_formasi, pendidikan)

        df_eligible = df_formasi[df_formasi["Status"] == "TERPENUHI"]

        if df_eligible.empty:
            error("Tidak ada formasi yang menerima pendidikan Anda.")
            return

        print(
            f"\n{C.GREEN}{C.BOLD}Formasi yang bisa Anda lamar: "
            f"{len(df_eligible)}{C.RESET}"
        )

        df_peserta = cari_peserta_by_formasi(df_eligible)

    else:

        info("Formasi kosong — mencari peserta berdasarkan daerah & pendidikan saja.")

        df_peserta = cari(daerah, pendidikan)

    print(f"\n{C.GREEN}Ditemukan {len(df_peserta)} peserta.{C.RESET}")

    tampilkan_tabel(df_peserta)

    jawab = input(
        f"\n{C.YELLOW}Ingin analisis nilai SKD? (Y/N): {C.RESET}"
    ).strip().lower()

    if jawab in ("y", "ya", "yes"):

        try:
            twk = int(input("Skor tryout TWK : "))
            tiu = int(input("Skor tryout TIU : "))
            tkp = int(input("Skor tryout TKP : "))

            q = input("Kuota formasi (Enter jika tidak tahu): ").strip()
            kuota = int(q) if q else None

        except ValueError:
            warning("Input skor harus berupa angka.")
            return

        analisis_peluang(df_peserta, twk, tiu, tkp, kuota=kuota)

    else:
        info("Analisis nilai dilewati.")


# ============================================================
# MENU 2: LACAK FORMASI PNS
# ============================================================

def menu_lacak_formasi():

    print(f"\n{C.CYAN}{C.BOLD}MENU 2: LACAK FORMASI PNS{C.RESET}")
    print(C.GRAY + "━" * 60 + C.RESET)

    daerah = input(f"{C.YELLOW}Daerah (Enter untuk semua): {C.RESET}").strip()
    pendidikan = input(f"{C.YELLOW}Pendidikan                : {C.RESET}").strip()

    if not pendidikan:
        warning("Pendidikan wajib diisi.")
        return

    print(
        f"\n{C.CYAN}Mencari formasi yang menerima pendidikan '{pendidikan}'..."
        f"{C.RESET}"
    )

    df_formasi = cari_formasi(daerah if daerah else None, None)

    if df_formasi.empty:
        error("Tidak ada formasi yang cocok.")
        return

    p_norm = norm(pendidikan)

    mask = df_formasi["syarat_norm"].apply(
        lambda x: is_syarat_terpenuhi(p_norm, x)
    )

    df_formasi = df_formasi[mask].reset_index(drop=True)

    if df_formasi.empty:
        error(f"Tidak ada formasi yang menerima pendidikan '{pendidikan}'.")
        return

    print(
        f"\n{C.GREEN}Ditemukan {len(df_formasi)} formasi yang bisa dilamar "
        f"dengan pendidikan '{pendidikan}'.{C.RESET}"
    )

    print(f"\n{C.CYAN}Menghitung statistik peserta...{C.RESET}")

    stats = get_formasi_stats(df_formasi)

    if not stats.empty:
        df_formasi = df_formasi.merge(
            stats, on=["instansi", "lokasi", "jabatan"], how="left"
        )

    if "jumlah" in df_formasi.columns:
        df_formasi = df_formasi.sort_values(
            "jumlah", ascending=False, na_position="last"
        ).reset_index(drop=True)

    tampilkan_formasi_lengkap(df_formasi)


# ============================================================
# MENU UTAMA
# ============================================================

def pilih_menu():

    clear()
    tampilkan_banner()

    status = check_db()

    if status == "missing":
        warning("Database belum tersedia.")
        info("Membangun database dari PDF (bisa lama)...")
        build_db()

    elif status == "no_daerah":
        warning("Database lama tidak memiliki data daerah.")
        info("Membangun ulang database dari PDF (bisa lama)...")
        build_db()

    elif status == "no_formasi":
        warning("Database lama belum memiliki tabel syarat pendidikan.")
        info("Memindai syarat pendidikan dari PDF (mode cepat)...")
        migrate_formasi_only()

    if check_db() != "ok":
        error("Database tidak siap. Program dihentikan.")
        return

    while True:

        print(f"\n{C.CYAN}{C.BOLD}PILIH MENU:{C.RESET}")
        print(f"  {C.GREEN}[1]{C.RESET} Cari Peserta & Analisis SKD")
        print(f"  {C.GREEN}[2]{C.RESET} Lacak Formasi PNS")
        print(f"  {C.GRAY}[0]{C.RESET} Keluar")

        pilihan = input(f"\n{C.YELLOW}Pilih menu: {C.RESET}").strip()

        if pilihan == "1":
            menu_cari_peserta()

        elif pilihan == "2":
            menu_lacak_formasi()

        elif pilihan == "0":
            sukses("Terima kasih telah menggunakan LANOX SKD System.")
            break

        else:
            warning("Pilihan tidak valid.")


# ============================================================
# MAIN
# ============================================================

if __name__ == "__main__":

    try:

        if len(sys.argv) > 1 and sys.argv[1] == "build":
            build_db()
            sys.exit()

        if len(sys.argv) > 1 and sys.argv[1] == "migrate":
            migrate_formasi_only()
            sys.exit()

        if len(sys.argv) >= 4 and sys.argv[1] == "cari":

            daerah = sys.argv[2]
            pendidikan = sys.argv[3]
            rest = sys.argv[4:]

            status = check_db()

            if status == "missing" or status == "no_daerah":
                warning("Database belum siap. Membangun dari PDF...")
                build_db()
            elif status == "no_formasi":
                warning("Memindai syarat pendidikan...")
                migrate_formasi_only()

            df = cari(daerah, pendidikan)
            print(f"\nDitemukan {len(df)} peserta.")
            tampilkan_tabel(df)

            if len(rest) >= 3:
                twk, tiu, tkp = map(int, rest[:3])
                kuota = int(rest[3]) if len(rest) >= 4 else None
                analisis_peluang(df, twk, tiu, tkp, kuota=kuota)

            sys.exit()

        pilih_menu()

    except KeyboardInterrupt:
        print(f"\n\n{C.YELLOW}Program dihentikan pengguna.{C.RESET}")

    except Exception as e:
        error(f"Terjadi kesalahan: {e}")
        raise
