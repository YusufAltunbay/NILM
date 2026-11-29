import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import html

import pandas as pd
import streamlit as st

from panel import allocation, blocks, charts, data, theme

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
    extras = data.my_extras()
    e1, e2 = st.columns([1.15, 1], gap="large")
    with e1:
        with st.form("extras_form", border=False):
            table = pd.DataFrame([{"Cihaz": k, "Güç (W)": w, "Günde (saat)": h} for k, (w, h) in extras.items()],
                                 columns=["Cihaz", "Güç (W)", "Günde (saat)"])
            edited = st.data_editor(
                table, num_rows="dynamic", hide_index=True, width="stretch", key="extras_editor",
                column_config={
                    "Cihaz": st.column_config.TextColumn("Cihaz", required=True, max_chars=30),
                    "Güç (W)": st.column_config.NumberColumn("Güç (W)", min_value=0, max_value=10000, step=10, format="%d"),
                    "Günde (saat)": st.column_config.NumberColumn("Günde (saat)", min_value=0.0, max_value=24.0, step=0.1, format="%.1f"),
                })
            st.caption("Satır eklemek için tablonun altındaki boş satıra yaz; silmek için satırı seçip çöp kutusuna bas.")
            if st.form_submit_button("Dağıt", type="primary", icon=":material/call_split:"):
                new = {}
                for _, r in edited.iterrows():
                    name = str(r["Cihaz"] or "").strip()
                    if name and name.lower() not in ("nan", "none"):
                        new[name[:1].upper() + name[1:]] = (float(r["Güç (W)"] or 0), float(r["Günde (saat)"] or 0))
                st.session_state["my_extras"] = new
                from panel import auth
                user = auth.current() or {}
                if user.get("house") is not None:
                    auth.set_extras(user["name"], new)
                st.toast(f"{len(new)} cihaza paylaştırıldı" if new else "Ek cihaz yok, hepsi 'diğer' olarak kaldı",
                         icon=":material/check_circle:")
                st.rerun()
    alloc = allocation.allocate_other(other / max(price, 1e-9), extras, days=30)
    theme.register_extras(list(extras))
    ext_kwh = {(theme.UNDEFINED_KEY if k == allocation.UNDEFINED else k): v for k, v in alloc.kwh.items()}
    with e2:
        if alloc.scaled:
            theme.callout("Girdiğin güç ve süreler sayaçta kalan enerjiden fazla; paylar <b>orantılı küçültüldü</b>.")
        theme.extras_list(ext_kwh, price)

    tl = pd.concat([dev["TL"], pd.Series({k: v * price for k, v in ext_kwh.items()})])
    kwh = pd.concat([dev["kWh"], pd.Series(ext_kwh)])
    tl, kwh = tl[theme.ordered(tl.index)], kwh[theme.ordered(kwh.index)]

    theme.section("Dağılım")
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
