from flask import Flask, request, render_template
import sqlite3
import os
import database

app = Flask(__name__)


def banco_ok():
    """Retorna True se o banco existe e tem as tabelas com dados."""
    if not os.path.exists(database.DB_PATH):
        return False
    conn = sqlite3.connect(database.DB_PATH)
    try:
        tabelas = {r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")}
        if "ENTREGAS" not in tabelas or "MOTORISTAS" not in tabelas:
            return False
        # Tem dados?
        n = conn.execute("SELECT COUNT(*) FROM ENTREGAS").fetchone()[0]
        return n > 0
    finally:
        conn.close()


# Garante o banco na importação (funciona com Gunicorn no Render)
if not banco_ok():
    print("Banco ausente/incompleto. Rodando carga...")
    database.carregar()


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


if __name__ == "__main__":
    app.run(debug=True, use_reloader=False)