from flask import Flask, request, render_template
import database

app = Flask(__name__)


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
    # SEMPRE apaga o banco e recria/popula antes de subir o Flask
    print("Recriando o banco de dados a partir do CSV...")
    database.carregar()
    print("Banco pronto. Subindo Flask...")

    app.run(debug=True, use_reloader=False)