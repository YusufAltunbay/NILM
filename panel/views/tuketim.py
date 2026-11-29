import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import html

import pandas as pd
import streamlit as st

from panel import blocks, charts, data, theme

pred, res, demo = data.load()
models, house, price = data.sidebar(pred, demo)

theme.page_header("Fatura dağılımı", chips=[data.house_name(house), "Aylık ortalama", f"{price:.2f} TL/kWh"])
model = data.one_model(models, "model_tuketim")
bill = data.bill_table(pred, model, house, price, other=True, monthly=True)
if bill.empty:
    st.error("Bu model ve ev için veri yok. Kenar çubuğundan başka bir seçim yapın.")
    st.stop()

MINE, SAMPLE = "Benim faturam", "Model doğruluğu (örnek ev ölçümü)"
b1, b2 = st.columns([1.3, 2], vertical_alignment="bottom")
with b1:
    blocks.bill_form("tk_bill")
mine = data.my_split(model, house, price)
with b2:
    if mine is None:
        theme.callout("Faturanı girersen bu sayfa <b>senin evine</b> göre hesaplanır. Şimdilik örnek evin ölçümü gösteriliyor.")
        mode = SAMPLE
    else:
        mode = st.segmented_control("Görünüm", [MINE, SAMPLE], default=MINE, key="tk_mode", label_visibility="collapsed") or MINE

if mode == MINE:
    dev, other = mine
    total = data.my_bill()
    top = dev["TL"].idxmax()
    theme.strip([dict(lab="Aylık faturan", num=f"{total:,.2f}", unit="TL", sub=f"{total / max(price, 1e-9):,.0f} kWh"),
                 dict(lab=f"{len(dev)} cihazın tahmini payı", num=f"{dev['TL'].sum():,.2f}", unit="TL",
                      sub=f"faturanın %{dev['TL'].sum() / total * 100:.0f}'i"),
                 dict(lab="En büyük kalem", num=f"{dev.loc[top, 'TL']:,.2f}", unit="TL", sub=theme.tr(top))])
    theme.callout(f"Faturanın yaklaşık <b>%{dev['TL'].sum() / total * 100:.0f}</b>'i bu {len(dev)} cihazdan, en büyük kalem "
                  f"<b>{html.escape(theme.tr(top))}</b>. Kalan <b>{other:,.0f} TL</b> diğer cihazlar; aşağıda kendi cihazlarına "
                  f"paylaştırabilirsin. Paylar <b>{html.escape(model)}</b> modelinin örnek evdeki ayrımından tahmin edildi.")

    # ---- Evimdeki diğer cihazlar: sayaçtaki 'diğer' enerjiyi kullanıcının cihazlarına paylaştırır (allocation.py)
    theme.section("Evimdeki diğer cihazlar",
                  f"5 cihaz dışında kalan {other:,.0f} TL'yi seçtiğin cihazlara paylaştırır. Tahmini dağılım (ölçüm değil).")
    ext_kwh = blocks.extras_editor(other, price)

    tl = pd.concat([dev["TL"], pd.Series({k: v * price for k, v in ext_kwh.items()})])
    kwh = pd.concat([dev["kWh"], pd.Series(ext_kwh)])
    tl, kwh = tl[theme.ordered(tl.index)], kwh[theme.ordered(kwh.index)]

    theme.section("Dağılım", f"Toplam senin faturan; {len(dev)} cihazın tutarı modelden gelir. Eklediğin cihazlar yalnızca "
                             f"kalan {other:,.0f} TL'yi paylaşır (ayrıntı aşağıda).")
    view = st.segmented_control("Görünüm", ["Halka", "Şerit", "Dikey şerit", "Çubuk"], default="Halka", key="view_mine",
                                label_visibility="collapsed") or "Halka"
    if view == "Halka":   # halka solda, kalemler sağda
        with st.container(key="mine_split"):   # halka kutusu tablo ile aynı yükseklikte (CSS: theme)
            c1, c2 = st.columns([1, 1.35], gap="large")
            with c1:
                st.altair_chart(charts.share_donut(tl), width="content")
            with c2:
                theme.share_table(tl, kwh)
    else:
        theme.legend(list(tl.index))
        chart = {"Şerit": charts.ribbon, "Dikey şerit": charts.stacked, "Çubuk": charts.bars}[view]
        st.altair_chart(chart(pd.DataFrame({"Tahmin (TL)": tl}), (("Senin faturan", "Tahmin (TL)"),)), width="stretch")
        theme.section("Fatura kalemleri")
        theme.share_table(tl, kwh)

    # ---- 'Diğer' dilimi yakından: büyük grafikte küçük kalan değişiklikler burada görünür
    if ext_kwh:
        exp_tl = pd.Series({n: w * h * 30 / 1000 * price for n, (w, h) in data.my_extras().items()}, dtype=float)
        ext_tl = pd.Series({k: v * price for k, v in ext_kwh.items()}, dtype=float)
        ext_tl = ext_tl[theme.ordered(ext_tl.index)]
        theme.section("Diğer cihazların payı",
                      f"Eklediğin cihazlar {other:,.0f} TL'lik 'diğer' dilimini paylaşır. Açık çubuk girdiğin güç ve süreyle "
                      "beklenen tutar, dolu çubuk faturaya yansıyan.")
        if exp_tl.sum() > other + 1e-6:
            theme.callout(f"Girdiğin cihazlar ayda <b>{exp_tl.sum():,.0f} TL</b> ediyor, sayaçta ise yalnızca <b>{other:,.0f} TL</b> kalıyor. "
                          f"Hepsi <b>%{other / exp_tl.sum() * 100:.0f}</b> oranında küçültüldü; bu yüzden bir cihazı büyütmek "
                          "diğerlerini küçültür, toplam değişmez.")
        st.altair_chart(charts.extras_bars(exp_tl, ext_tl), width="stretch")
    st.stop()

theme.bill_strip(bill)
theme.callout(theme.summary_sentence(bill))

theme.section("Dağılım")
blocks.bill_view(bill, key="view_tuketim", default="Şerit")

theme.section("Fatura kalemleri")
theme.ledger(bill)
out = bill.drop(columns="Gün").rename_axis("Cihaz").reset_index()
out["Cihaz"] = out["Cihaz"].map(theme.tr)
st.download_button("Tabloyu indir (CSV)", out.round(4).to_csv(index=False).encode("utf-8-sig"),
                   file_name=f"fatura_ev{house}_{model}.csv", mime="text/csv")
