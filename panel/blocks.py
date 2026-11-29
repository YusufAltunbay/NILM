"""İki sayfada ortak kullanılan arayüz blokları."""
import html

import numpy as np

import pandas as pd
import streamlit as st

from nilm import config
from nilm.eval import metrics
from panel import charts, theme

_VIEWS = {
    "Şerit": "Üst çubuk gerçek faturayı, alt çubuk tahmini gösterir. Dilimler aynı ölçekte olduğu için farklar doğrudan görülür.",
    "Dikey şerit": "Sol sütun gerçek, sağ sütun tahmin edilen fatura. Dilimlerin yüksekliği her cihazın tutarıdır (TL).",
    "Halka": "Her halka, faturanın cihazlar arasındaki payını gösterir. Ortadaki sayı toplam tutardır (TL).",
    "Çubuk": "Her cihaz için gerçek (dolu çubuk) ve tahmin edilen (açık dolgulu çubuk) fatura yan yana.",
}


def bill_view(bill, key: str, default: str = "Şerit", series=charts.SERIES):
    """Fatura için Şerit / Dikey şerit / Halka / Çubuk seçicisi ve seçilen grafik. series: çizilecek sütunlar."""
    view = st.segmented_control("Görünüm", list(_VIEWS), default=default, key=key, label_visibility="collapsed") or default
    theme.legend(list(bill.index))
    chart = {"Şerit": charts.ribbon, "Dikey şerit": charts.stacked, "Halka": charts.donut, "Çubuk": charts.bars}[view]
    st.altair_chart(chart(bill, series), width="stretch")


SMOOTH = {"Yok": 1, "Hafif": 5, "Orta": 15, "Güçlü": 60}


def on_bands(ts, y, thr):
    """Cihazın AÇIK olduğu dönemler (çok fazlaysa çizilmez)."""
    on = y > thr
    edges = np.flatnonzero(np.diff(np.r_[False, on, False].astype(int)))
    if 0 < len(edges) // 2 <= 400:
        t = np.asarray(ts)
        return pd.DataFrame({"start": t[edges[0::2]], "end": t[np.minimum(edges[1::2], len(t)) - 1]})
    return None


def smooth_view(g: pd.DataFrame, models, smooth: str, max_points: int = 2500):
    """Grafik için yumuşatılmış ve seyreltilmiş kopya (metrikler ham veriden hesaplanır)."""
    cols = ["Gerçek", "Toplam"] + [f"m{i}" for i in range(len(models))]
    view = g[["timestamp"] + cols].copy()
    if SMOOTH[smooth] > 1:
        view[cols] = view[cols].rolling(SMOOTH[smooth], min_periods=1, center=True).mean()
    step = max(1, len(view) // max_points)
    return view.iloc[::step], step


def window_stats(g: pd.DataFrame, dev: str, models, price: float):
    """Pencere için gerçek ve her model için kWh, TL, MAE, F1."""
    from panel import data
    dt = data.dt()
    thr = config.ON_THRESHOLD_W.get(dev, config.DEFAULT_ON_THRESHOLD_W)
    y = g["Gerçek"].to_numpy()
    out = {"real": dict(kwh=metrics.energy_kwh(y, dt), tl=metrics.bill_tl(y, dt, price)), "models": {}}
    for i, m in enumerate(models):
        p = g[f"m{i}"].to_numpy()
        ok = ~np.isnan(p)
        if not ok.any():
            continue
        out["models"][m] = dict(kwh=metrics.energy_kwh(p[ok], dt), tl=metrics.bill_tl(p[ok], dt, price),
                                mae=metrics.mae(y[ok], p[ok]), f1=metrics.f1_on_off(y[ok], p[ok], thr))
    return out


def window_cards(g: pd.DataFrame, dev: str, models, price: float):
    """Gerçek + her model için bir kart; her ölçütte en iyi olan işaretlenir."""
    st_ = window_stats(g, dev, models, price)
    real, ms = st_["real"], st_["models"]
    multi = len(ms) > 1
    best_mae = min((v["mae"] for v in ms.values()), default=None)
    best_f1 = max((v["f1"] for v in ms.values()), default=None)
    best_kwh = min((abs(v["kwh"] - real["kwh"]) for v in ms.values()), default=None)
    items = [dict(color=theme.color(dev), name=f"Gerçek: {theme.tr(dev)}", big=f"{real['kwh']:,.3f}", unit="kWh",
                  sub=f"{real['tl']:,.2f} TL (pencere içinde)")]
    for m, v in ms.items():
        diff = (v["kwh"] - real["kwh"]) / real["kwh"] * 100 if real["kwh"] else 0.0
        items.append(dict(
            color=theme.mcolor(m), name=m, big=f"{v['kwh']:,.3f}", unit="kWh", sub=f"gerçeğe göre %{diff:+.1f}",
            tag="en yakın enerji" if multi and abs(v["kwh"] - real["kwh"]) == best_kwh else "",
            rows=[("Ortalama hata (MAE)", f"{v['mae']:,.1f} W", multi and v["mae"] == best_mae),
                  ("AÇIK/KAPALI (F1)", f"{v['f1']:.2f}", multi and v["f1"] == best_f1),
                  ("Fatura farkı", f"{v['tl'] - real['tl']:+,.2f} TL", False)]))
    theme.cards(items)
    return st_


def compare_view(wfull: pd.DataFrame, dev: str, models, start, end, price: float, smooth="Hafif",
                 show_agg=False, show_on=False, show_err=False, height=400):
    """Seçili pencerede gerçek + tüm modeller tek grafikte, altında model kartları."""
    g = wfull[(wfull["timestamp"] >= start) & (wfull["timestamp"] <= end)]
    if g.empty:
        st.info("Bu aralıkta veri yok. Pencereyi genişletin.")
        return None
    thr = config.ON_THRESHOLD_W.get(dev, config.DEFAULT_ON_THRESHOLD_W)
    bands = on_bands(g["timestamp"], g["Gerçek"].to_numpy(), thr) if show_on else None
    view, step = smooth_view(g, models, smooth)
    theme.model_legend(models, real_color=theme.color(dev), real_label=f"Gerçek: {theme.tr(dev)}")
    st.altair_chart(charts.series_multi(view, dev, models, show_agg, bands, height), width="stretch")
    if show_err:
        theme.section("Hata")
        for i, m in enumerate(models):
            st.caption(m)
            st.altair_chart(charts.residual(view.assign(Tahmin=view[f"m{i}"])), width="stretch")
    window_cards(g, dev, models, price)
    return g


def _save_bill(key: str):
    from panel import data
    b = float(st.session_state.get(key, 0.0))
    data.save_bill(b)
    st.toast(f"Faturan kaydedildi: {b:,.0f} TL" if b else "Fatura kaldırıldı, örnek ev gösteriliyor", icon=":material/check_circle:")


def bill_form(key: str):
    """Aylık fatura girişi: Enter ya da 'Uygula'. Değer tüm sayfalarda ortak (data.my_bill)."""
    from panel import data
    k = f"{key}_in"
    st.session_state.setdefault(k, data.my_bill())
    with st.form(f"{key}_form", border=False, enter_to_submit=True):
        f1, f2 = st.columns([1.7, 1], vertical_alignment="bottom")
        f1.number_input("Aylık elektrik faturan (TL)", 0.0, 100000.0, step=50.0, key=k,
                        help="Faturandaki toplam tutar. 0 bırakırsan örnek evin ölçümü gösterilir. Enter ya da Uygula.")
        f2.form_submit_button("Uygula", type="primary", icon=":material/bolt:", on_click=_save_bill, args=(k,), width="stretch")


# ---- Evimdeki diğer cihazlar: modern cihaz listesi (anında kaydedilir) ----
# Hızlı ekleme için tipik değerler (W, günde saat). VARSAYIM; kullanıcı her satırda değiştirebilir.
COMMON_DEVICES = {
    "Klima": (1200.0, 3.0), "Çay makinesi": (1500.0, 1.0), "Elektrikli fırın": (2000.0, 0.5),
    "Saç kurutma makinesi": (1800.0, 0.2), "Elektrikli süpürge": (1400.0, 0.3), "Modem": (12.0, 24.0),
    "Kombi": (120.0, 8.0), "Su sebili": (500.0, 2.0), "Elektrikli ısıtıcı": (2000.0, 2.0),
    "Kurutma makinesi": (2500.0, 0.5), "Oyun konsolu": (150.0, 2.0), "Derin dondurucu": (150.0, 8.0),
}


def _slug(name: str) -> str:
    import zlib
    return format(zlib.crc32(name.encode()), "x")


def _x_update(name: str):
    from panel import data
    ex = data.my_extras()
    k = _slug(name)
    ex[name] = (float(st.session_state.get(f"xw_{k}", ex[name][0]) or 0), float(st.session_state.get(f"xh_{k}", ex[name][1]) or 0))
    data.save_extras(ex)


def _x_delete(name: str):
    from panel import data
    ex = data.my_extras()
    ex.pop(name, None)
    k = _slug(name)
    for key in (f"xw_{k}", f"xh_{k}"):
        st.session_state.pop(key, None)
    data.save_extras(ex)
    st.toast(f"{name} kaldırıldı", icon=":material/delete:")


def _x_add(name: str, w: float, h: float):
    from panel import data
    name = (name or "").strip()
    if not name:
        st.toast("Cihaz adı boş olamaz", icon=":material/error:")
        return
    name = name[:1].upper() + name[1:]
    ex = data.my_extras()
    if name in ex:
        st.toast(f"{name} zaten listede", icon=":material/info:")
        return
    ex[name] = (float(w), float(h))
    data.save_extras(ex)
    st.toast(f"{name} eklendi", icon=":material/add_task:")


def _x_quick():
    pick = st.session_state.get("x_quick")
    if pick:
        _x_add(pick, *COMMON_DEVICES[pick])
    st.session_state["x_quick"] = None


def _x_custom():
    _x_add(st.session_state.get("x_new_name", ""), st.session_state.get("x_new_w", 100.0), st.session_state.get("x_new_h", 1.0))
    st.session_state["x_new_name"] = ""


def _x_reset():
    from panel import allocation, data
    for k in list(st.session_state):
        if str(k).startswith(("xw_", "xh_")):
            st.session_state.pop(k)
    data.save_extras({k[:1].upper() + k[1:]: v for k, v in allocation.DEFAULT_EXTRA_DEVICES.items()})
    st.toast("Başlangıç listesine dönüldü", icon=":material/restart_alt:")


def extras_editor(other_tl: float, price: float):
    """Kullanıcının ek cihazları: her satırda güç ve günlük süre; sayaçtaki 'diğer' enerji bunlara paylaştırılır
    (allocation.py). Değişiklikler anında kaydedilir. -> {cihaz ya da theme.UNDEFINED_KEY: aylık kWh}."""
    from panel import allocation, data
    extras = data.my_extras()
    alloc = allocation.allocate_other(other_tl / max(price, 1e-9), extras, days=30)
    theme.register_extras(list(extras))
    kwh = {(theme.UNDEFINED_KEY if k == allocation.UNDEFINED else k): v for k, v in alloc.kwh.items()}
    total = max(sum(kwh.values()), 1e-9)

    top1, top2, top3 = st.columns([3, 1.1, 1.3], vertical_alignment="center")
    with top1:
        if alloc.scaled:
            theme.callout("Girdiğin güç ve süreler sayaçta kalan enerjiden fazla; paylar <b>orantılı küçültüldü</b>.")
    with top2:
        with st.popover("Cihaz ekle", icon=":material/add:", width="stretch"):
            st.pills("Hızlı ekle (tipik değerlerle)", [n for n in COMMON_DEVICES if n not in extras], key="x_quick",
                     selection_mode="single", on_change=_x_quick)
            st.text_input("Ya da kendin yaz", key="x_new_name", placeholder="ör. Akvaryum")
            n1, n2 = st.columns(2)
            n1.number_input("Güç (W)", 0.0, 10000.0, 100.0, 10.0, key="x_new_w")
            n2.number_input("Günde (saat)", 0.0, 24.0, 1.0, 0.25, key="x_new_h")
            st.button("Ekle", on_click=_x_custom, type="primary", icon=":material/add:", width="stretch")
    with top3:
        st.button("Başlangıç listesi", on_click=_x_reset, icon=":material/restart_alt:", width="stretch")

    st.markdown('<div class="xhead"><span>Cihaz</span><span>Güç (W)</span><span>Günde kullanım</span><span>Aylık tahmini pay</span><span></span></div>',
                unsafe_allow_html=True)
    for name, (w, h) in extras.items():
        k = _slug(name)
        st.session_state.setdefault(f"xw_{k}", float(w))
        st.session_state.setdefault(f"xh_{k}", float(h))
        v = kwh.get(name, 0.0)
        with st.container(key=f"xrow_{k}"):
            c0, c1, c2, c3, c4 = st.columns([1.5, 0.95, 1.9, 1.5, 0.3], vertical_alignment="center", gap="small")
            c0.markdown(f'<div class="xname"><i style="background:{theme.color(name)}"></i><b>{html.escape(name)}</b>'
                        f'<small>{w * h * 30 / 1000:,.1f} kWh beklenen</small></div>', unsafe_allow_html=True)
            c1.number_input("Güç (W)", 0.0, 10000.0, step=10.0, key=f"xw_{k}", on_change=_x_update, args=(name,),
                            label_visibility="collapsed", format="%.0f")
            c2.slider("Günde (saat)", 0.0, 24.0, step=0.25, key=f"xh_{k}", on_change=_x_update, args=(name,),
                      label_visibility="collapsed", format="%.2f sa")
            c3.markdown(f'<div class="xpay"><span class="xb"><i style="width:{max(1.5, v / total * 100):.1f}%;background:{theme.color(name)}"></i></span>'
                        f'<b>{v * price:,.0f} TL</b><small>{v:,.1f} kWh</small></div>', unsafe_allow_html=True)
            c4.button("", key=f"xdel_{k}", icon=":material/delete:", on_click=_x_delete, args=(name,), type="tertiary",
                      help=f"{name} cihazını kaldır")
    und = kwh.get(theme.UNDEFINED_KEY, 0.0)
    st.markdown(f'<div class="xund"><span><i></i>Tanımsız diğer</span><small>bekleme yükleri, listede olmayan cihazlar ve '
                f'modelin ayıramadığı kısım</small><b>{und * price:,.0f} TL</b></div>', unsafe_allow_html=True)
    if not extras:
        st.caption("Listede cihaz yok; 'Cihaz ekle' ile ekleyebilirsin.")
    return kwh
