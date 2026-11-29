import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import streamlit as st

from panel import blocks, charts, data, insights, savings, theme

pred, res, demo = data.load()
models, house, price = data.sidebar(pred, demo)
theme.page_header("Tasarruf senaryosu", chips=[data.house_name(house), f"{price:.2f} TL/kWh"])
model = data.one_model(models, "model_tasarruf")
bill = data.bill_table(pred, model, house, price, other=True, monthly=True)
if bill.empty:
    st.error("Bu ev için veri yok.")
    st.stop()

house_tl = float(bill["Gerçek (TL)"].sum())  # örnek evin aylık sayaç faturası
b1, b2 = st.columns([1.3, 2], vertical_alignment="center")
with b1:
    blocks.bill_form("ts_bill")
my_bill = data.my_bill()
m_all = savings.monthly(bill)
m = m_all.drop(index="other", errors="ignore")
other = max(0.0, house_tl - float(m["TL"].sum()))  # sayaç faturasından cihaz tahminleri çıkınca kalan
if my_bill > 0:
    m, other = savings.fit_to_bill(m, house_tl, my_bill, price)
    note = (f"Cihaz payları örnek evin ölçümlerinden tahmin edildi: bu {len(m)} cihaz "
            f"faturanın yaklaşık **%{m['TL'].sum() / my_bill * 100:.0f}**'i, kalan **{other:,.0f} TL** diğer cihazlar "
            "(aydınlatma, TV, ısıtma...).")
else:
    note = (f"Örnek evin aylık faturası yaklaşık **{house_tl:,.0f} TL**; bunun **{m['TL'].sum():,.0f} TL**'si bu "
            f"{len(m)} cihaz. Kendi faturanı girersen hesaplar senin evine göre ölçeklenir.")
with b2:
    st.markdown(note)
apps = list(m.index)
K = lambda a: f"ts_cut_{a}"  # noqa: E731
for a in apps:
    st.session_state.setdefault(K(a), 0)


def _saved_pct() -> float:
    """Kaydırıcılardaki senaryonun tüm faturaya oranı (%)."""
    sc = savings.scenario(m, {a: st.session_state[K(a)] for a in apps})
    tot = float(m["TL"].sum()) + other
    return float(sc["Tasarruf TL"].sum()) / tot * 100 if tot else 0.0


def _manual():
    """Kaydırıcı elle değişince seçili hazır senaryo artık geçerli değil."""
    st.session_state["ts_preset"] = None


def set_all(pct: int):
    for a in apps:
        st.session_state[K(a)] = pct
    st.session_state["ts_preset"] = None


def apply_preset():
    p = st.session_state.get("ts_preset")
    if p:
        for a, pct in savings.preset_cuts(apps, p).items():
            st.session_state[K(a)] = pct
        st.toast(f"{p} senaryo: faturada %{_saved_pct():.1f} düşüş", icon=":material/tune:")


def add_one(a, pct):
    st.session_state[K(a)] = pct
    st.session_state["ts_preset"] = None
    st.toast(f"{theme.tr(a)} %{pct} senaryoya eklendi: faturada toplam %{_saved_pct():.1f} düşüş", icon=":material/add_task:")


def apply_target():
    """Hedef değişince plan doğrudan senaryoya uygulanır (kaydırıcılar, grafikler ve öneriler birlikte güncellenir)."""
    target = int(st.session_state.get("ts_target", 10))
    plan, ok, _ = savings.plan_for_target(m, target, other)
    for a in apps:
        st.session_state[K(a)] = plan.get(a, 0)
    st.session_state["ts_preset"] = None
    got = _saved_pct()
    st.toast(f"Hedef %{target}: plan senaryoya uygulandı (%{got:.1f} düşüş)" if ok else
             f"Hedef %{target} gerçekçi sınırların üstünde; ulaşılabilen en yüksek plan uygulandı (%{got:.1f})",
             icon=":material/flag:")


# ---- 1. hedef: kullanıcı önce ne kadar düşürmek istediğini söyler, plan aşağıdaki senaryoya işlenir
theme.section("Hedefe göre plan", "Hedefi değiştirince plan aşağıdaki senaryoya hemen uygulanır.")
t1, t2 = st.columns([1, 2], vertical_alignment="bottom")
with t1:
    target = st.number_input("Faturayı yüzde kaç düşürmek istiyorsun?", 1, 50, 10, step=1, key="ts_target", on_change=apply_target)
plan, ok, potential = savings.plan_for_target(m, target, other)
total_tl = m["TL"].sum() + other
now_pct = _saved_pct()
applied = all(st.session_state[K(a)] == plan.get(a, 0) for a in apps)
with t2:
    if plan:
        txt = ", ".join(f"{theme.tr(a)} %{p}" for a, p in plan.items())
        done = savings.scenario(m, plan)["Tasarruf TL"].sum()
        st.markdown(f"**Plan:** {txt}. Aylık yaklaşık **{done:,.2f} TL** tasarruf."
                    + ("" if ok else f" Gerçekçi toplam potansiyel ayda {potential:,.0f} TL (%{potential / total_tl * 100:.0f}), hedef bunun üstünde."))
        if applied:
            st.caption(f"Senaryoda uygulanıyor: faturada %{now_pct:.1f} düşüş.")
        else:
            st.button(f"Planı senaryoya uygula (şu an %{now_pct:.1f})", on_click=apply_target, icon=":material/check:")


def scenario_view():   # parça (fragment) değil: hedef, senaryo ve öneriler aynı çalıştırmada birlikte güncellensin
    left, right = st.columns([0.9, 1.9], gap="large")
    with left:
        theme.section("Senaryo")
        st.segmented_control("Hazır senaryo", list(savings.PRESETS), key="ts_preset", on_change=apply_preset,
                             label_visibility="collapsed")
        for a in theme.ordered(apps):
            st.slider(theme.demoji(a), 0, savings.MAX_CUT, step=savings.STEP, key=K(a), format="%d%%", on_change=_manual,
                      help=f"Bu cihaz için gerçekçi azaltma: %{savings.tip_range(a)[0]}-{savings.tip_range(a)[1]}")
        st.button("Sıfırla", on_click=set_all, args=(0,), icon=":material/restart_alt:")
    cuts = {a: st.session_state[K(a)] for a in apps}
    sc = savings.scenario(m, cuts)
    saved, total = sc["Tasarruf TL"].sum(), sc["TL"].sum() + other
    with right:
        theme.section("Önce ve sonra")
        theme.strip([
            dict(lab="Aylık tasarruf", num=f"{saved:,.2f}", unit="TL", sub=f"{sc['Tasarruf kWh'].sum():,.1f} kWh", tone="ok" if saved > 0 else "", small=True),
            dict(lab="Yıllık tasarruf", num=f"{saved * 12:,.0f}", unit="TL", sub=f"%{saved / total * 100 if total else 0:.1f} düşüş", small=True),
            dict(lab="Yeni aylık fatura", num=f"{total - saved:,.2f}", unit="TL", sub=f"Şimdi {total:,.2f} TL", small=True),
        ])
        before = m[["TL"]].rename(columns={"TL": "Tahmin (TL)"})
        after = sc[["Yeni TL"]].rename(columns={"Yeni TL": "Tahmin (TL)"})
        if other > 0:
            before.loc["other"] = other
            after.loc["other"] = other
        theme.legend(list(before.index))
        st.altair_chart(charts.stacked_multi({"Şimdi": before, "Senaryo": after}), width="stretch")
    if saved > 0:
        theme.section("Cihaz cihaz tasarruf")
        st.altair_chart(charts.savings_bars(sc), width="stretch")


scenario_view()

theme.section("Öncelikli öneriler", "Kazancı en yüksek olandan başlar. Azaltma oranları ve kullanım bilgileri tahminidir.")
F1_MIN = 0.5   # modelin açık/kapalı ayrımı bundan zayıfsa kullanım sayısı gösterilmez (gürültü çevrim gibi görünür)
_r = res[res["dataset"].str.contains(rf"house{house}\(") & (res["model"] == model)]
f1_of = _r.groupby("appliance")["f1"].mean().to_dict()
sug = savings.suggestions(m, other=other)
if sug:
    best = sug[0]
    theme.callout(f"En büyük fırsat: <b>{theme.tr(best['appliance'])}</b>. Ayda tahminen <b>{best['low']:,.0f}-{best['high']:,.0f} TL</b> tasarruf mümkün.")
cols = st.columns(len(sug)) if sug else []
for n, (col, sg) in enumerate(zip(cols, sug), 1):
    a = sg["appliance"]
    f1 = f1_of.get(a)
    if f1 is not None and f1 < F1_MIN:
        facts = [("Kullanım sayısı", "gösterilmiyor"), ("Neden", f"model bu cihazı zayıf ayırıyor (F1 {f1:.2f})")]
    else:
        facts = [(k + " (tahmini)" if k in ("Kullanım", "Çalışma çevrimi") else k, v)
                 for k, v in insights.describe(data.usage_facts(house, model, a, price))]
    rows = [(k, v, False) for k, v in facts] + [("Faturadaki payı", f"%{sg['share']:.0f}", False)]
    with col:
        theme.cards([dict(color=theme.color(a), name=theme.tr(a), rank=n, first=n == 1, tag="önce bunu dene" if n == 1 else "",
                          big=f"{sg['low']:,.0f}-{sg['high']:,.0f}", unit="TL/ay", sub=sg["tip"], rows=rows)], min_h=330)
        st.button(f"Senaryoya ekle (%{sg['mid_pct']})", key=f"add_{a}", on_click=add_one, args=(a, sg["mid_pct"]),
                  icon=":material/add:", width="stretch")
