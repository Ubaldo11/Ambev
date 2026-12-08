"""
database.py — Carrega o CSV diário da Ambev no SQLite (ambev.db) e expõe consultas.

Uso:
    python database.py              # roda a carga (cria/popula se necessário)
    from database import pesquisa   # só importa a função (não roda carga)
"""

import sqlite3
import os
import pandas as pd

# ---------------------------------------------------------------------------
# CONFIG
# ---------------------------------------------------------------------------
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH  = os.path.join(BASE_DIR, "ambev.db")
CSV_PATH = os.path.join(BASE_DIR, "data", "ambev.csv")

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


def banco_ok():
    """Retorna True se o banco existe, tem as tabelas e tem dados."""
    if not os.path.exists(DB_PATH):
        return False
    try:
        conn = sqlite3.connect(DB_PATH)
        try:
            tabelas = {r[0] for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'")}
            if "ENTREGAS" not in tabelas or "MOTORISTAS" not in tabelas:
                return False
            n = conn.execute("SELECT COUNT(*) FROM ENTREGAS").fetchone()[0]
            return n > 0
        finally:
            conn.close()
    except sqlite3.DatabaseError:
        return False


# ---------------------------------------------------------------------------
# Carga (só roda se o banco não existir ou estiver vazio)
# ---------------------------------------------------------------------------
def carregar():
    # 1. Lê o CSV
    df = pd.read_csv(CSV_PATH, sep=SEP, encoding=ENCODING)
    df.columns = df.columns.str.strip().str.lower()
    print(f"CSV lido: {len(df)} linhas, {len(df.columns)} colunas")

    # 2. Valida colunas
    necessarias = {
        COL_MOTORISTA, COL_PLACA, COL_TOUR_ID,
        COL_LOJA, COL_STATUS, COL_DATA, COL_ORDEM, COL_LOJA_ID,
    }
    faltando = necessarias - set(df.columns)
    if faltando:
        raise ValueError(f"CSV não tem as colunas: {faltando}")

    # 3. Seleciona só o que interessa
    cols_usadas = [COL_LOJA, COL_MOTORISTA, COL_PLACA, COL_LOJA_ID,
                   COL_TOUR_ID, COL_STATUS, COL_DATA, COL_ORDEM]
    df = df[cols_usadas].copy().dropna(how="all")

    # 4. Data: ISO 8601 UTC -> Brasília
    df[COL_DATA] = pd.to_datetime(df[COL_DATA], utc=True, errors="coerce")
    linhas_antes = len(df)
    df = df.dropna(subset=[COL_DATA])
    if len(df) < linhas_antes:
        print(f"Aviso: {linhas_antes - len(df)} linha(s) com data inválida removida(s).")

    df[COL_DATA] = df[COL_DATA].dt.tz_convert(TZ_BRASILIA)
    df["data_dia"]  = df[COL_DATA].dt.strftime("%Y-%m-%d")
    df["data_hora"] = df[COL_DATA].dt.strftime("%H:%M:%S")

    # 5. Tipos numéricos
    df[COL_TOUR_ID] = pd.to_numeric(df[COL_TOUR_ID], errors="coerce").astype("Int64")
    df[COL_ORDEM]   = pd.to_numeric(df[COL_ORDEM],   errors="coerce").astype("Int64")

    # 6. Deriva as 2 tabelas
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

    # 6.1. Validação de integridade
    orfaos = df_ent[~df_ent["motorista"].isin(df_mot["motorista"])]
    if len(orfaos) > 0:
        print(f"Aviso: {len(orfaos)} entrega(s) com motorista inexistente.")

    # 7. Cria as tabelas se não existirem e carrega (SEM apagar o banco)
    conexao = conectar()
    try:
        cursor = conexao.cursor()
        cursor.executescript("""
        CREATE TABLE IF NOT EXISTS MOTORISTAS (
            motorista TEXT PRIMARY KEY,
            placa     TEXT NOT NULL,
            tour_id   INTEGER NOT NULL UNIQUE,
            data      TEXT
        );

        CREATE TABLE IF NOT EXISTS ENTREGAS (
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
# Execução direta: roda a carga (se necessário)
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    if banco_ok():
        print("Banco já existe e tem dados. Nada a fazer.")
    else:
        print("Banco ausente/vazio. Rodando carga...")
        carregar()