"""Launch exclusively through run.ps1 (localhost, no remote assets or credentials)."""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import altair as alt
import pandas as pd
import streamlit as st

from shukatu_analytics.api import collect
from shukatu_analytics.demo import demo_bundle
from shukatu_analytics.metrics import (
    ad_totals,
    candidate_insights,
    daily_kpis,
    diagnostic_summary,
    divide,
    export_csv,
    frame,
    funnel_arpdau,
    measured_arpdau,
    month_projection,
    select,
    simulation,
    strict_sum,
)
from shukatu_analytics.model import SafeError
from shukatu_analytics.security import load_config

st.set_page_config(page_title="就活アプリ 管理者分析", page_icon="📊", layout="wide")
st.title("広告収益・利用状況の分析")
st.caption("管理者専用 / ローカル処理 / 設定変更・配信操作なし")

today = datetime.now(ZoneInfo("Asia/Tokyo")).date()
mode = st.sidebar.radio("データ", ["モック（認証不要）", "実データ（読み取り専用）"])
period = st.sidebar.selectbox(
    "期間（日本時間の暦日を初期値に使用）", ["本日", "昨日", "直近7日", "直近30日", "直近90日", "任意期間"], index=2
)
if period == "任意期間":
    chosen = st.sidebar.date_input("開始日・終了日", (today - timedelta(days=6), today), max_value=today)
    if len(chosen) != 2:
        st.info("開始日と終了日を指定してください。")
        st.stop()
    start, end = chosen
elif period == "昨日":
    start = end = today - timedelta(days=1)
else:
    count = {"本日": 1, "直近7日": 7, "直近30日": 30, "直近90日": 90}[period]
    end, start = today, today - timedelta(days=count - 1)
if end < start or (end - start).days >= 366:
    st.error("期間は1～366日で指定してください。")
    st.stop()

platform_options = ["ALL", "Android", "iOS"]
if mode.startswith("実データ"):
    try:
        configured = sorted({target["platform"] for target in load_config()["targets"]})
        platform_options = configured if len(configured) == 1 else ["ALL"] + configured
    except SafeError as exc:
        st.info(exc.code)
        st.stop()
platform = st.sidebar.selectbox("OS", platform_options)
country = st.sidebar.text_input("国コード（空欄は全世界）", max_chars=2).upper().strip()
if country and (len(country) != 2 or not country.isascii() or not country.isalpha()):
    st.error("国はJP、USなどの2文字コードで指定してください。")
    st.stop()
force = st.sidebar.checkbox("キャッシュを使わず取得", value=False)
identity = (mode, str(start), str(end), platform, country)
fetch = st.sidebar.button("データを取得・更新", type="primary")

if mode.startswith("モック"):
    bundle = demo_bundle(start, end)
    # Filter both sources consistently. Unique mock counts cannot be recomputed from marginal segments.
    if platform != "ALL" or country:
        st.info(
            "モックのOS・国フィルターは収益・診断のみの例です。ユーザーとの結合指標は無効にします。実APIでは両ソースを同条件で取得します。"
        )
        bundle.config["production_data_verified"] = False
        for key in ("admob", "ga_diagnostics"):
            bundle.reports[key].rows = [
                r
                for r in bundle.reports[key].rows
                if (platform == "ALL" or r.get("platform") == platform) and (not country or r.get("country") == country)
            ]
    st.warning("モックデータです。表示金額・改善候補・予測は実績ではありません。12日前に欠損を含みます。")
else:
    if fetch:
        try:
            config = load_config()
            with st.spinner("集計データを取得中（90日は数分かかる場合があります）…"):
                st.session_state["bundle"] = collect(config, start, end, platform, country, force)
                st.session_state["identity"] = identity
        except SafeError as exc:
            st.error(exc.code)
            st.stop()
        except Exception:
            st.error("取得を開始できませんでした。READMEの認証・設定・ローカル保存先を確認してください。")
            st.stop()
    if st.session_state.get("identity") != identity:
        st.info(
            "READMEのOAuth認証と外部設定を済ませ、「データを取得・更新」を押してください。実データ取得失敗時にモックへ切り替えることはありません。"
        )
        st.stop()
    bundle = st.session_state["bundle"]

currency = bundle.config["currency"]
st.caption(f"選択期間 {start} ～ {end} / 通貨 {currency} / 空欄=欠損・計測対象外。明示的なAPIの0だけを0と表示。")
ad_report = bundle.reports["admob"]
ga_report = bundle.reports["ga_daily"]
st.caption(
    f"AdMob日付境界: {ad_report.metadata.get('timezone', '未取得')} / GA4日付境界: {ga_report.metadata.get('timeZone', '未取得')}。当日・直近48時間は暫定値。"
)
if not bundle.config.get("production_data_verified"):
    st.warning("本番ストリーム・開発トラフィック除外が未確認です。結合指標と改善判定は保留します。")
stamps = [r.fetched_at for r in bundle.reports.values() if r.status in ("ok", "partial", "missing")]
if stamps:
    stamp = datetime.fromisoformat(min(stamps)).astimezone(ZoneInfo("Asia/Tokyo"))
    st.caption(f"構成データの最終取得日時（最古の取得分）: {stamp:%Y-%m-%d %H:%M:%S %Z} / 15分のローカルキャッシュあり")
for key, report in bundle.reports.items():
    if report.status not in ("ok", "missing"):
        st.warning(f"{key}: {report.status} — {' / '.join(report.warnings)}")

current = select(frame(ad_report), start, end)
daily = daily_kpis(bundle, start, end)
totals = ad_totals(current)


def number(value, digits=0):
    return "—" if value is None or pd.isna(value) else f"{value:,.{digits}f}"


def show_table(df, name, report=None):
    if df.empty:
        st.info("該当データなし。未取得と0を区別するため空のまま表示します。")
    else:
        st.dataframe(df, hide_index=True, width="stretch")
    st.download_button(
        "CSVを保存",
        export_csv(df, report, bundle.demo),
        file_name=f"{name}_{start}_{end}.csv",
        mime="text/csv",
        key="csv_" + name,
    )


def chart(df, columns, title, percent=False):
    st.markdown(f"**{title}**")
    if df.empty or not set(columns) <= set(df.columns):
        st.info("表示できるデータがありません。")
        return
    # Keep explicit null values so gaps are not silently joined/filled.
    chart_dates = pd.DataFrame({"date": pd.date_range(start, end).strftime("%Y-%m-%d")})
    long = chart_dates.merge(df[["date"] + columns], on="date", how="left").melt(
        "date", var_name="metric", value_name="value"
    )
    figure = (
        alt.Chart(long)
        .mark_line(point=True, invalid="break-paths-show-domains")
        .encode(
            x=alt.X("date:T", title="各APIの暦日"),
            y=alt.Y("value:Q", title=title, axis=alt.Axis(format=".0%") if percent else alt.Axis()),
            color="metric:N",
            tooltip=["date:T", "metric:N", "value:Q"],
        )
    )
    st.altair_chart(figure, width="stretch")


overview, comparisons, users, diagnostics, scenarios, state = st.tabs(
    ["収益・推移", "収益の内訳", "利用・継続率", "診断・改善候補", "収益シミュレーション", "取得状態・制約"]
)
with overview:
    stats = totals.iloc[0] if not totals.empty else {}
    columns = st.columns(4)
    for col, label, key, digits in zip(
        columns,
        [f"推定収益 ({currency})", "リクエスト", "マッチ数", "インプレッション"],
        ["revenue", "requests", "matched", "impressions"],
        [2, 0, 0, 0],
    ):
        col.metric(label, number(stats.get(key), digits))
    st.caption("収益はAdMobのみ。欠損日や部分取得がある場合、表示金額は取得済み分の小計です。GA4収益は加算しません。")
    month_actual, month_forecast, complete = month_projection(bundle)
    left, right = st.columns(2)
    left.metric(f"今月取得済み収益 ({currency})", number(month_actual, 2))
    right.metric(f"月末予測・単純日割り ({currency})", number(month_forecast, 2))
    st.caption(
        "今月はAdMob日付境界。本日を除いた全日が揃った場合のみ月末予測を算出。推定・未確定値で、季節性は考慮しません。"
        + (" 今月のデータに欠損があります。" if not complete else "")
    )
    chart(daily, ["revenue"], f"日別推定収益 ({currency})")
    chart(daily, ["ecpm"], f"eCPM ({currency})")
    chart(daily, ["match_rate", "show_rate"], "マッチ率・表示率", percent=True)
    chart(daily, ["arpdau"], f"ARPDAU ({currency} / user-day)")
    chart(daily, ["impressions_per_dau"], "1ユーザー1日あたり広告表示回数")
    value, provenance = measured_arpdau(bundle, start, end)
    st.caption("ARPDAU算出元: " + provenance)
    show_table(daily, "daily_kpis", ad_report)
    st.caption(
        "ARPDAUは行のarpdau_source参照。CSVのAdMob取得時刻は収益系列の時刻。GA4系列の取得時刻は取得状態タブで確認してください。"
    )

with comparisons:
    for dimension, label in (
        ("format", "広告形式"),
        ("ad_unit", "広告ユニット"),
        ("platform", "OS"),
        ("country", "国"),
    ):
        st.markdown(f"**{label}別**")
        grouped = ad_totals(current, [dimension])
        if not grouped.empty:
            grouped["revenue_share"] = [divide(v, strict_sum(grouped["revenue"])) for v in grouped["revenue"]]
            st.bar_chart(grouped, x=dimension, y="revenue")
        show_table(grouped, dimension, ad_report)
    st.caption(
        "全期間のeCPM=収益合計÷表示合計×1000、マッチ率=マッチ合計÷リクエスト合計、表示率=表示合計÷マッチ合計。日別率の単純平均は使いません。"
    )

with users:
    chart(daily, ["dau", "new_users"], "DAU・新規ユーザー")
    rolling = frame(bundle.reports["ga_rolling"])
    if not rolling.empty:
        pivot = (
            rolling.pivot(index="date", columns="window", values="users")
            .rename(columns={7: "WAU_7days", 30: "MAU_30days"})
            .reset_index()
        )
        chart(pivot, [c for c in ("WAU_7days", "MAU_30days") if c in pivot], "WAU・MAU（各日までの重複除外）")
    chart(daily, ["average_engagement_seconds"], "平均エンゲージメント秒 / アクティブユーザー")
    period_users = bundle.reports["ga_period"]
    st.caption(
        "選択期間の重複排除ユーザー数は日別値やOS別値を合計せず、期間全体で別途取得します。MAUは過去30日、GA4のactive28DayUsersは使用しません。"
    )
    period_df = frame(period_users).rename(columns={"dau": "period_active_users"})
    if not period_df.empty:
        period_df["average_engagement_seconds"] = [
            divide(s, u) for s, u in zip(period_df["engagement_seconds"], period_df["period_active_users"])
        ]
    show_table(period_df, "period_users", period_users)
    retained = frame(bundle.reports["ga_retention"])
    st.markdown("**D1・D7・D30（初回利用日コホート、当日再訪率）**")
    st.caption(
        "未成熟はimmature、行がない場合はmissing。0%に置換しません。累積再訪率ではありません。直近の成熟値も反映遅延に注意してください。"
    )
    if not retained.empty:
        pivot = (
            retained.pivot(index="date", columns="day", values="retention")
            .rename(columns={1: "D1", 7: "D7", 30: "D30"})
            .reset_index()
        )
        chart(pivot, [c for c in ("D1", "D7", "D30") if c in pivot], "継続率", percent=True)
    show_table(retained, "retention", bundle.reports["ga_retention"])
    st.markdown("**アプリバージョン別利用**")
    versions = frame(bundle.reports["ga_versions"])
    if not versions.empty:
        versions["average_engagement_seconds"] = [
            divide(s, u) for s, u in zip(versions["engagement_seconds"], versions["dau"])
        ]
        versions = versions.rename(columns={"dau": "period_active_users"})
    show_table(versions, "versions", bundle.reports["ga_versions"])
    st.caption(
        "AdMobのAPP_VERSION_NAMEと推定収益は組合せ制限があるため、バージョン別はGA4利用状況を表示します。バージョンをまたぐユーザーを合算しません。"
    )

with diagnostics:
    diagnostic_report = bundle.reports["ga_diagnostics"]
    diagnostic_df = frame(diagnostic_report)
    summary = diagnostic_summary(diagnostic_df)
    st.markdown("**広告形式・配置別の取得成績**")
    show_table(summary, "diagnostic_summary", diagnostic_report)
    st.caption(
        "loadFailedには準備失敗・中断（error_code=-1）も含まれます。requestに対する失敗率とは異なります。refreshFailedはSDK自動更新の別系列。診断impressionは自動ad_impressionに加算しません。"
    )
    if not diagnostic_df.empty:
        skips = diagnostic_df.loc[(diagnostic_df["ad_format"] == "appOpen") & (diagnostic_df["action"] == "skipped")]
        st.markdown("**アプリ起動時広告の見送り理由**")
        show_table(
            skips.groupby("reason", dropna=False)["eventCount"].sum().reset_index()
            if "reason" in skips
            else pd.DataFrame(),
            "app_open_skips",
            diagnostic_report,
        )
        st.markdown("**配置の表示貢献度（実収益の帰属ではありません）**")
        contribution = (
            diagnostic_df.loc[diagnostic_df["action"] == "impression"]
            .groupby(["ad_format", "placement"])["eventCount"]
            .sum()
            .reset_index()
        )
        show_table(contribution, "placement_contribution", diagnostic_report)
    st.caption(
        "バナーは複数画面で広告ユニットを共有するため、正確な配置別収益は取得できません。少ない表示数は低い収益性を意味しません。"
    )
    ad_today = datetime.now(ZoneInfo(bundle.config["expected_admob_timezone"])).date()
    analysis_end = min(end, ad_today - timedelta(days=2))
    n = max(0, (analysis_end - start).days + 1)
    analysis_current = select(current, start, analysis_end)
    previous = select(frame(ad_report), start - timedelta(days=n), start - timedelta(days=1))
    history_complete = previous.empty is False and previous["date"].nunique() == n
    comparable = (
        bundle.config.get("production_data_verified")
        and ad_report.status == "ok"
        and n > 0
        and history_complete
        and analysis_current["date"].nunique() == n
    )
    st.markdown("**過去・同形式の比較から見た改善候補**")
    st.caption(f"反映遅延を避け、{analysis_end}までのデータを比較します。比較期間の欠損時は保留します。")
    show_table(candidate_insights(analysis_current, previous, comparable), "candidates", ad_report)
    st.caption(
        "探索用の候補です。eCPMの変動は有意差を保証しません。国構成・曜日・季節性・在庫を確認してください。低マッチが継続する場合は同意/ID/通信/配信制限を先に確認し、その後メディエーションを検討します。"
    )
    st.markdown("**広告表示回数と継続率の関係**")
    if not retained.empty:
        association = daily[["date", "impressions_per_dau"]].merge(
            retained.loc[retained["day"] == 7, ["date", "retention", "cohort_users", "status"]], on="date"
        )
        usable = association.dropna(subset=["impressions_per_dau", "retention"])
        if (
            len(usable) >= 7
            and usable["cohort_users"].sum() >= 100
            and bundle.reports["ga_retention"].status == "ok"
            and bundle.config.get("production_data_verified")
        ):
            st.altair_chart(
                alt.Chart(usable)
                .mark_circle()
                .encode(x="impressions_per_dau:Q", y="retention:Q", tooltip=["date", "cohort_users", "retention"]),
                width="stretch",
            )
        else:
            st.info("成熟コホート100人・比較可能日7日未満、または欠損があるため関係の判定を保留します。")
        show_table(association, "exposure_retention", bundle.reports["ga_retention"])
    st.caption(
        "全ユーザーの日次露出と、その日初回利用したユーザーのD7を並べた集計比較です。同じ個人の広告回数と継続率ではなく、因果関係は示せません。頻度変更は現時点では推奨せず、将来の対照実験で継続率を確認してください。"
    )
    show_table(diagnostic_df, "diagnostics", diagnostic_report)

with scenarios:
    st.markdown("**実測ARPDAUを一定とした規模別シナリオ**")
    measured, reason = measured_arpdau(bundle, start, end)
    st.write(f"基準ARPDAU: {number(measured, 4)} {currency}")
    st.caption(reason + "。当日は基準から除外。月30日・年365日、成長率や費用を含まない売上シナリオです。")
    show_table(simulation(measured), "measured_arpdau_scenarios")
    st.markdown("**広告ファネルを変更する仮定シナリオ**")
    st.caption(
        "予測値です。広告の実装・頻度・メディエーションの設定は変更しません。入力を増やしても継続率への影響は計算できません。"
    )
    source = st.radio("シナリオの入力基準", ["リクエスト数から計算", "表示回数から計算"])
    ecpm = st.number_input(
        f"仮定eCPM ({currency})",
        min_value=0.0,
        value=float(stats.get("ecpm")) if stats.get("ecpm") is not None and not pd.isna(stats.get("ecpm")) else 100.0,
    )
    if source.startswith("リクエスト"):
        request_count = st.number_input("1人1日あたり仮定リクエスト数", min_value=0.0, value=5.0)
        match_rate = st.slider("仮定マッチ率", 0.0, 1.0, 0.8)
        show_rate = st.slider("仮定表示率", 0.0, 1.0, 0.8)
        scenario = funnel_arpdau(request_count, match_rate, show_rate, ecpm)
    else:
        impression_count = st.number_input("1人1日あたり仮定表示回数", min_value=0.0, value=3.0)
        scenario = impression_count * ecpm / 1000
        st.caption("表示回数にはマッチ・表示の過程が含まれるため、各率を再度掛けません。")
    st.write(f"仮定ARPDAU: {scenario:,.4f} {currency}")
    show_table(simulation(scenario), "hypothetical_scenarios")

with state:
    st.dataframe(
        pd.DataFrame(
            [
                {
                    "report": name,
                    "source": r.source,
                    "status": r.status,
                    "rows": len(r.rows),
                    "fetched_at_utc": r.fetched_at,
                    "timezone": r.metadata.get("timezone", r.metadata.get("timeZone")),
                    "warnings": " / ".join(r.warnings),
                }
                for name, r in bundle.reports.items()
            ]
        ),
        hide_index=True,
        width="stretch",
    )
    for name, report in bundle.reports.items():
        with st.expander(name + " の集計条件・警告"):
            st.json(report.metadata)
            for warning in report.warnings:
                st.write(warning)
    st.info(
        "ok=取得成功 / missing=該当行なし / not_configured=計測定義未登録 / unsupported=API組合せ非対応 / partial=不完全・集計制限 / permission・authentication・quota・failed=取得失敗 / immature=継続率の観測期間未経過。"
    )
    st.caption(
        "API失敗時はキャッシュの古い成功値へ自動的に差し替えません。タイムゾーン不一致時のARPDAUは、連携確認済みのGA4収益を同じGA4日付境界で使う場合のみ表示します。両ソースが異なる日付境界のままのAdMob/DAUは算出しません。"
    )
