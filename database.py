"""
database.py — Carrega o CSV diário da Ambev no SQLite (ambev.db) e expõe consultas.

Uso:
    python database.py     # roda a carga (lê CSV -> recria banco -> popula)
    from database import pesquisa   # só importa a função (não roda carga)
"""
import os
import sqlite3
import pandas as pd

# ---------------------------------------------------------------------------
# CONFIG
# ---------------------------------------------------------------------------
CSV_PATH = "data/ambev.csv"
DB_PATH  = "ambev.db"
SEP      = ";"
ENCODING = "utf-8"

TZ_BRASILIA = "America/Sao_Paulo"

COL_MOTORISTA = "driver_name"
COL_PLACA     = "truck_license_plate"
COL_TOUR_ID   = "tour_display_id"
COL_LOJA      = "poc_name"
COL_LOJA_ID   = "poc_external_id"
COL_STATUS    = "status"
COL_DATA      = "trip_start_timestamp"
COL_ORDEM     = "visit_order"


# ---------------------------------------------------------------------------
# Conexão
# ---------------------------------------------------------------------------
def conectar():
    conexao = sqlite3.connect(DB_PATH)
    conexao.execute("PRAGMA foreign_keys = ON;")
    return conexao


# ---------------------------------------------------------------------------
# Carga (só roda quando você executa `python database.py`)
# ---------------------------------------------------------------------------
def carregar():
    import os

    print(f"[DEBUG] CWD: {os.getcwd()}")
    print(f"[DEBUG] DB_PATH: {DB_PATH}")
    print(f"[DEBUG] Absoluto: {os.path.abspath(DB_PATH)}")
    print(f"[DEBUG] Existe? {os.path.exists(DB_PATH)}")

    # -----------------------------------------------------------------
    # 1. Lê o CSV
    # -----------------------------------------------------------------
    df = pd.read_csv(CSV_PATH, sep=SEP, encoding=ENCODING)
    df.columns = df.columns.str.strip().str.lower()
    print(f"CSV lido: {len(df)} linhas, {len(df.columns)} colunas")

    # -----------------------------------------------------------------
    # 2. Valida colunas
    # -----------------------------------------------------------------
    necessarias = {
        COL_MOTORISTA, COL_PLACA, COL_TOUR_ID,
        COL_LOJA, COL_STATUS, COL_DATA, COL_ORDEM, COL_LOJA_ID,
    }
    faltando = necessarias - set(df.columns)
    if faltando:
        raise ValueError(f"CSV não tem as colunas: {faltando}")

    # -----------------------------------------------------------------
    # 3. Seleciona só o que interessa
    # -----------------------------------------------------------------
    cols_usadas = [COL_LOJA, COL_MOTORISTA, COL_PLACA, COL_LOJA_ID,
                   COL_TOUR_ID, COL_STATUS, COL_DATA, COL_ORDEM]
    df = df[cols_usadas].copy().dropna(how="all")

    # -----------------------------------------------------------------
    # 4. Data: ISO 8601 UTC -> Brasília
    # -----------------------------------------------------------------
    df[COL_DATA] = pd.to_datetime(df[COL_DATA], utc=True, errors="coerce")
    linhas_antes = len(df)
    df = df.dropna(subset=[COL_DATA])
    if len(df) < linhas_antes:
        print(f"Aviso: {linhas_antes - len(df)} linha(s) com data inválida removida(s).")

    df[COL_DATA] = df[COL_DATA].dt.tz_convert(TZ_BRASILIA)
    df["data_dia"]  = df[COL_DATA].dt.strftime("%Y-%m-%d")
    df["data_hora"] = df[COL_DATA].dt.strftime("%H:%M:%S")

    # -----------------------------------------------------------------
    # 5. Tipos numéricos
    # -----------------------------------------------------------------
    df[COL_TOUR_ID] = pd.to_numeric(df[COL_TOUR_ID], errors="coerce").astype("Int64")
    df[COL_ORDEM]   = pd.to_numeric(df[COL_ORDEM],   errors="coerce").astype("Int64")

    # -----------------------------------------------------------------
    # 6. Deriva as 2 tabelas
    # -----------------------------------------------------------------
    df_mot = (
        df[[COL_MOTORISTA, COL_PLACA, COL_TOUR_ID, "data_dia"]]
        .dropna(subset=[COL_MOTORISTA])
        .drop_duplicates(subset=[COL_MOTORISTA])
        .rename(columns={
            COL_MOTORISTA: "motorista",
            COL_PLACA:     "placa",
            COL_TOUR_ID:   "tour_id",
            "data_dia":    "data",
        })
        .reset_index(drop=True)
    )

    df_ent = (
        df[[COL_LOJA, COL_LOJA_ID, COL_MOTORISTA, COL_STATUS, "data_dia", "data_hora", COL_ORDEM]]
        .dropna(subset=[COL_MOTORISTA])
        .rename(columns={
            COL_LOJA:      "loja",
            COL_LOJA_ID:   "loja_id",
            COL_MOTORISTA: "motorista",
            COL_STATUS:    "status",
            "data_dia":    "data",
            "data_hora":   "hora",
            COL_ORDEM:     "ordem",
        })
        .reset_index(drop=True)
    )

    print(f"MOTORISTAS: {len(df_mot)} | ENTREGAS: {len(df_ent)}")

    # -----------------------------------------------------------------
    # 7. Apaga o banco e recria do zero
    # -----------------------------------------------------------------
    if os.path.exists(DB_PATH):
        os.remove(DB_PATH)
        print(f"Banco '{DB_PATH}' apagado.")
    else:
        print(f"[DEBUG] Arquivo NÃO existe em {os.path.abspath(DB_PATH)}")

    conexao = conectar()
    try:
        cursor = conexao.cursor()
        cursor.executescript("""
        CREATE TABLE MOTORISTAS (
            motorista TEXT PRIMARY KEY,
            placa     TEXT NOT NULL,
            tour_id   INTEGER NOT NULL UNIQUE,
            data      TEXT
        );

        CREATE TABLE ENTREGAS (
            loja      TEXT NOT NULL,
            loja_id   TEXT,
            motorista TEXT NOT NULL,
            status    TEXT,
            data      TEXT,
            hora      TEXT,
            ordem     INTEGER,
            FOREIGN KEY (motorista) REFERENCES MOTORISTAS(motorista)
        );
        """)

        df_mot.to_sql("MOTORISTAS", conexao, if_exists="append", index=False)
        df_ent.to_sql("ENTREGAS",    conexao, if_exists="append", index=False)
        conexao.commit()
    finally:
        conexao.close()

    print("Carga concluída.")


# ---------------------------------------------------------------------------
# Consulta: rota do motorista que atende a loja
# ---------------------------------------------------------------------------
def pesquisa(termo):
    conexao = conectar()
    conexao.row_factory = sqlite3.Row
    try:
        cursor = conexao.cursor()

        # 1. Acha o motorista pela loja (nome OU id)
        cursor.execute("""
            SELECT motorista
            FROM ENTREGAS
            WHERE loja LIKE ? OR loja_id = ?
            LIMIT 1
        """, (f"%{termo}%", termo))
        row = cursor.fetchone()
        if row is None:
            return None
        motorista = row["motorista"]

        # 2. Pega a rota inteira desse motorista
        cursor.execute("""
            SELECT e.ordem, e.loja, e.loja_id, e.hora, e.status, e.data,
                   m.tour_id, m.placa, m.data AS motorista_data
            FROM ENTREGAS e
            JOIN MOTORISTAS m ON m.motorista = e.motorista
            WHERE e.motorista = ?
            ORDER BY e.ordem
        """, (motorista,))
        linhas = cursor.fetchall()

        if not linhas:
            return None

        termo_lower = termo.lower()
        primeira = linhas[0]
        return {
            "motorista": motorista,
            "tour_id":   primeira["tour_id"],
            "placa":     primeira["placa"],
            "data":      primeira["motorista_data"],
            "hora":      primeira["hora"],
            "entregas": [
                {
                    "ordem":   r["ordem"],
                    "loja":    r["loja"],
                    "loja_id": r["loja_id"],
                    "status":  r["status"],
                    "data":    r["data"],
                    "buscada": (
                        termo_lower in (r["loja"] or "").lower()
                        or termo == (r["loja_id"] or "")
                    ),
                }
                for r in linhas
            ],
        }
    finally:
        conexao.close()

# ---------------------------------------------------------------------------
# Execução direta: roda a carga
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    carregar()