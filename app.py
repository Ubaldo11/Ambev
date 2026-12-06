from flask import Flask, request, render_template
import database

app = Flask(__name__)


@app.route("/", methods=["GET"])
def index():
    return render_template("index.html")


@app.route("/pesquisa", methods=["POST"])
def busca_entregas():
    loja = request.form.get("loja", "").strip()

    if not loja:
        return render_template("index.html", erro="Digite o nome da loja.")

    rota = database.pesquisa(loja)

    if rota is None:
        return render_template(
            "index.html",
            erro=f'Nenhuma loja encontrada com "{loja}".'
        )

    return render_template(
        "resultado.html",
        termo=loja,
        rota=rota,
        loja_buscada=loja.lower(),
    )


if __name__ == "__main__":
    app.run(debug=True)