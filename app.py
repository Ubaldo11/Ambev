from flask import Flask, request, render_template
import sqlite3
import os
import database

app = Flask(__name__)


# ---------------------------------------------------------------------------
# Garante que o banco existe e está populado antes de subir o Flask
# ---------------------------------------------------------------------------
def garantir_banco():
    """Se o banco não existir ou não tiver as tabelas, roda a carga."""
    precisa_carregar = False

    if not os.path.exists(database.DB_PATH):
        print(f"Banco '{database.DB_PATH}' não encontrado. Rodando carga...")
        precisa_carregar = True
    else:
        conn = sqlite3.connect(database.DB_PATH)
        try:
            tabelas = {
                r[0] for r in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                )
            }
        finally:
            conn.close()

        if "ENTREGAS" not in tabelas or "MOTORISTAS" not in tabelas:
            print("Tabelas não encontradas no banco. Rodando carga...")
            precisa_carregar = True

    if precisa_carregar:
        try:
            database.carregar()
            print("Carga concluída.")
        except Exception as e:
            print(f"ERRO na carga: {e}")
            raise SystemExit(1)


# ---------------------------------------------------------------------------
# Rotas
# ---------------------------------------------------------------------------
@app.route("/", methods=["GET"])
def index():
    return render_template("index.html")


@app.route("/pesquisa", methods=["POST"])
def busca_entregas():
    termo = request.form.get("loja", "").strip()
    if not termo:
        return render_template("index.html", erro="Digite o nome ou o ID da loja.")

    rota = database.pesquisa(termo)
    if rota is None:
        return render_template(
            "index.html",
            erro=f'Nenhuma loja encontrada com "{termo}".'
        )

    return render_template("resultado.html", termo=termo, rota=rota)


# ---------------------------------------------------------------------------
# Execução
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    garantir_banco()
    app.run(debug=True)