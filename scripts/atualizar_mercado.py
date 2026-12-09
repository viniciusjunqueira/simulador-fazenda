#!/usr/bin/env python3
"""Busca cotações públicas e grava mercado.json para o simulador.

Fontes (Scot Consultoria; Notícias Agrícolas como reserva):
  - boi gordo: praças MG B.Horizonte e MG Norte
  - mercado futuro: curva B3 do boi gordo (último ajuste)
  - reposição: macho nelore MG (desmama, bezerro, garrote, boi magro) e vaca boiadeira MG
  - grãos: milho em praças de MG (sem frete)
Se uma fonte falhar, o valor anterior é mantido.
O arquivo gerado é criptografado pelo workflow antes de ir para o repositório público.
Só usa a biblioteca padrão do Python.
"""
import html, json, re, sys, urllib.request
from datetime import datetime, timezone, timedelta
from pathlib import Path

SAIDA = Path(sys.argv[1] if len(sys.argv) > 1 else "mercado.json")
UA = {"User-Agent": "Mozilla/5.0 (compatible; simulador-fazenda/1.0)"}
URL_BOI = "https://www.scotconsultoria.com.br/cotacoes/boi-gordo/"
URL_FUT = "https://www.scotconsultoria.com.br/cotacoes/mercado-futuro/"
URL_GRAOS = "https://www.scotconsultoria.com.br/cotacoes/graos/"
URL_NA = "https://www.noticiasagricolas.com.br/cotacoes/boi-gordo"
FRETE_MILHO = 8.0  # R$/saca do Triângulo/Patos de Minas até Curvelo (estimativa)
URL_SCOT = "https://www.scotconsultoria.com.br/cotacoes/reposicao/"
BRT = timezone(timedelta(hours=-3))
MESES = {"Janeiro": "jan", "Fevereiro": "fev", "Março": "mar", "Abril": "abr", "Maio": "mai", "Junho": "jun",
         "Julho": "jul", "Agosto": "ago", "Setembro": "set", "Outubro": "out", "Novembro": "nov", "Dezembro": "dez"}


def baixar(url):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=40) as r:
        return r.read().decode("utf-8", errors="ignore")


def texto(s):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s))).strip()


def br(v):
    return float(v.replace(".", "").replace(",", "."))


def tabelas(pagina):
    return [texto(t) for t in re.findall(r"<table.*?</table>", pagina, re.S)]


MESES_CURTO = {"Jan": "jan", "Fev": "fev", "Mar": "mar", "Abr": "abr", "Mai": "mai", "Jun": "jun",
               "Jul": "jul", "Ago": "ago", "Set": "set", "Out": "out", "Nov": "nov", "Dez": "dez"}


def boi_na(pagina):  # reserva: Notícias Agrícolas
    out = {}
    for t in tabelas(pagina):
        if "B.Horizonte" in t and "Município" in t:
            m = re.search(r"MG B\.Horizonte (\d+,\d+)", t)
            n = re.search(r"MG Norte (\d+,\d+)", t)
            if m:
                out["arroba_bh"] = br(m.group(1))
            if n:
                out["arroba_mg_norte"] = br(n.group(1))
        if "Fechamento (R$/@)" in t and "Contrato" in t and "b3" not in out:
            curva = [(MESES.get(a, a[:3].lower()) + "/" + b[-2:], br(v))
                     for a, b, v in re.findall(r"([A-Za-zç]+)/(\d{4}) (\d+,\d+)", t)]
            if curva:
                out["b3"] = curva
                d = re.search(r"Atualizado em: (\d{2}/\d{2}/\d{4})", t)
                out["b3_data"] = d.group(1) if d else ""
    return out


def scot_boi(pagina):
    out = {}
    for t in tabelas(pagina):
        if "Mercado Físico" in t and "B.Horizonte" in t:
            m = re.search(r"MG B\.Horizonte (\d+,\d+)", t)
            n = re.search(r"MG Norte (\d+,\d+)", t)
            d = re.search(r"Mercado Físico - (\d{2}/\d{2}/\d{4})", t)
            if m:
                out["arroba_bh"] = br(m.group(1))
                out["boi_data"] = d.group(1) if d else ""
            if n:
                out["arroba_mg_norte"] = br(n.group(1))
    return out


def scot_futuro(pagina):
    for t in tabelas(pagina):
        if "MERCADO FUTURO DO BOI GORDO" in t:
            curva = [(MESES_CURTO.get(a, a.lower()) + "/" + b, br(v2))
                     for a, b, v1, v2 in re.findall(r"\b([A-Z][a-z]{2})/(\d{2}) (\d+,\d+) (\d+,\d+)", t)]
            d = re.search(r"MERCADO FUTURO DO BOI GORDO - (\d{2}/\d{2}/\d{4})", t)
            if curva:
                return {"b3": curva, "b3_data": d.group(1) if d else ""}
    return {}


def scot_graos(pagina):
    for t in tabelas(pagina):
        if "MILHO -" in t[:20]:
            i, j = t.find(" MG "), t.find(" SC ")
            vals = [br(v) for v in re.findall(r"(\d+,\d+)", t[i:j])] if i > 0 else []
            d = re.search(r"MILHO - (\d{2}/\d{2}/\d{4})", t)
            if vals:
                return {"milho_mg": round(sum(vals) / len(vals), 2), "milho_data": d.group(1) if d else ""}
    return {}


def scot(pagina):
    out = {}
    for t in tabelas(pagina):
        if t.startswith("MACHO NELORE") and " MG " in t:
            out["scot_data"] = re.search(r"MACHO NELORE - (\d{2}/\d{2}/\d{4})", t).group(1)
            nums = re.search(r" MG ((?:\d+,\d+ ){11}\d+,\d+)", t).group(1).split()
            v = [br(x) for x in nums]  # boi magro, garrote, bezerro, desmama: (R$/cab, R$/kg, troca)
            for i, k in enumerate(["boimagro", "garrote", "bezerro", "desmama"]):
                out[k] = {"cab": v[3 * i], "kg": v[3 * i + 1], "troca": v[3 * i + 2]}
        if t.startswith("FÊMEA NELORE") and " MG " in t:
            nums = re.search(r" MG ((?:\d+,\d+ ){2}\d+,\d+)", t).group(1).split()
            out["vaca_boiadeira"] = {"cab": br(nums[0]), "kg": br(nums[1]), "troca": br(nums[2])}
    return out


def r5(x):
    return round(x / 5) * 5


def main():
    antigo = json.loads(SAIDA.read_text("utf-8")) if SAIDA.exists() else {}
    bruto = dict(antigo.get("bruto", {}))
    status = {}
    fontes = [("boi", URL_BOI, scot_boi), ("futuro", URL_FUT, scot_futuro), ("reposicao", URL_SCOT, scot), ("milho", URL_GRAOS, scot_graos)]
    for nome, url, fn in fontes:
        try:
            novo = fn(baixar(url))
            if not novo:
                raise ValueError("tabela não encontrada")
            bruto.update(novo)
            status[nome] = "ok"
        except Exception as e:  # mantém valores anteriores
            status[nome] = f"falhou: {e.__class__.__name__}: {e}"[:200]
            print(f"[aviso] {nome}: {status[nome]}", file=sys.stderr)
    if status.get("boi") != "ok" or status.get("futuro") != "ok":
        try:
            na = boi_na(baixar(URL_NA))
            if status.get("boi") != "ok" and "arroba_bh" in na:
                bruto["arroba_bh"] = na["arroba_bh"]; status["boi"] = "ok (reserva)"
            if status.get("futuro") != "ok" and "b3" in na:
                bruto["b3"], bruto["b3_data"] = na["b3"], na.get("b3_data", ""); status["futuro"] = "ok (reserva)"
        except Exception as e:
            print(f"[aviso] reserva: {e}", file=sys.stderr)

    if "arroba_bh" not in bruto or "desmama" not in bruto:
        print("Sem dados mínimos; mercado.json não foi alterado.", file=sys.stderr)
        return 1 if not antigo else 0

    a = bruto["arroba_bh"]
    prem = {
        "arrobaHoje": a,
        "desmama_troca": bruto["desmama"]["troca"],
        "recria_troca": bruto["desmama"]["troca"],
        "garrote_troca": bruto["garrote"]["troca"],
        "boimagro_troca": bruto["boimagro"]["troca"],
    }
    # O simulador usa a relação de troca sobre a @ de MG. A Scot calcula a troca sobre a @ do estado, e a diferença é pequena.
    if "milho_mg" in bruto:
        prem["conc"] = round((bruto["milho_mg"] + FRETE_MILHO) / 60 + 0.33, 2)  # milho posto Curvelo + núcleo/proteico (≈ R$ 0,33/kg)
    # Cenário base: vencimento mais longo da B3 ajustado pela base MG (B3 mais próximo − @ MG)
    if bruto.get("b3"):
        base_mg = bruto["b3"][0][1] - a
        base = bruto["b3"][-1][1] - base_mg
        for i, f in enumerate([0.80, 0.875, 0.95, 1.0, 1.075, 1.15], 1):
            prem[f"cen{i}"] = r5(base * f)

    d = lambda k: bruto.get(k, "")
    itens = [
        ["Boi gordo – MG Belo Horizonte (Scot)", f"R$ {a:.2f}/@".replace(".", ","), d("boi_data"), "Scot Consultoria", URL_BOI],
    ]
    if "arroba_mg_norte" in bruto:
        itens.append(["Boi gordo – MG Norte (Scot)", f"R$ {bruto['arroba_mg_norte']:.2f}/@".replace(".", ","), d("boi_data"), "Scot Consultoria", URL_BOI])
    for mes, v in bruto.get("b3", []):
        itens.append([f"B3 boi gordo – {mes}", f"R$ {v:.2f}/@".replace(".", ","), d("b3_data"), "B3 (ajuste) via Scot Consultoria", URL_FUT])
    nomes = {"desmama": "desmama 195 kg", "bezerro": "bezerro 240 kg", "garrote": "garrote 300 kg", "boimagro": "boi magro 375 kg"}
    for k, n in nomes.items():
        x = bruto[k]
        itens.append([f"Reposição MG – {n}", f"R$ {x['cab']:,.2f}/cab · troca {x['troca']:.2f} @".replace(",", "X").replace(".", ",").replace("X", "."), d("scot_data"), "Scot Consultoria", URL_SCOT])
    if "vaca_boiadeira" in bruto:
        x = bruto["vaca_boiadeira"]
        itens.append(["Vaca boiadeira MG 330 kg (magra, não prenhe)", f"R$ {x['cab']:,.2f}/cab · troca {x['troca']:.2f} @".replace(",", "X").replace(".", ",").replace("X", "."), d("scot_data"), "Scot Consultoria", URL_SCOT])
    if "milho_mg" in bruto:
        itens.append(["Milho – média praças MG (Triângulo, Unaí, Patos), sem frete", f"R$ {bruto['milho_mg']:.2f}/sc 60 kg".replace(".", ","), d("milho_data"), "Scot Consultoria / AgRural", URL_GRAOS])
    itens += [
        ["Silagem de milho a granel – Curvelo", "R$ 350/t (anúncio, fixo)", "dez/2026", "MF Rural", "https://www.mfrural.com.br/produtos/3-360/nutricao-animal-silagem-de-milho/minas-gerais"],
        ["Vagão forrageiro 8 m³ novo", "R$ 32–48 mil (anúncios, fixo)", "dez/2026", "MF Rural", "https://www.mfrural.com.br/busca/vagao-forrageiro"],
        ["Vaca prenhe – região", "≈ 15 @ (estimativa, fixo)", "—", "Conferir em leilões de Curvelo / Sete Lagoas", ""],
        ["Diesel S10 – Curvelo", "R$ 6,30/L (estimativa, fixo)", "—", "Conferir no posto local", ""],
    ]
    agora = datetime.now(BRT).strftime("%d/%m/%Y %H:%M")
    dados = {"atualizado": agora, "status": status, "premissas": prem, "bruto": bruto, "itens": itens}
    if antigo and {k: v for k, v in antigo.items() if k not in ("atualizado", "status")} == \
            {k: v for k, v in dados.items() if k not in ("atualizado", "status")}:
        dados["atualizado"] = antigo.get("atualizado", agora)  # nada mudou: não gera commit à toa
        dados["status"] = antigo.get("status", status)
    SAIDA.write_text(json.dumps(dados, ensure_ascii=False, indent=1), "utf-8")
    print(json.dumps({"status": status, "premissas": prem}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
