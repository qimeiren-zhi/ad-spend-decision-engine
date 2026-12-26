import { AlertTriangle, X } from "lucide-react";
import { useTranslation } from "react-i18next";
import { CUSTOM } from "../theme/customTokens";
import type { BacktestReport, DecisionSnapshot, ModelKey } from "../types/snapshot";
import { formatNumber, formatScientific } from "../utils/format";
import { F2HairlineLineChart } from "./charts/F2HairlineLineChart";

interface Props {
  open: boolean;
  snapshot: DecisionSnapshot;
  backtest: BacktestReport | null;
  onClose: () => void;
}

const MODEL_ORDER: ModelKey[] = ["baseline0", "baseline1", "proposed"];

/**
 * Slide-over Evidence & Audit drawer.
 * ALL technical/academic methodology fields (WLS, MBB, Bootstrap, Kish N_eff,
 * c_dof, transition lag, endogeneity) live strictly inside this collapsible drawer.
 */
export function EvidenceDrawer({ open, snapshot, backtest, onClose }: Props) {
  const { t } = useTranslation();

  if (!open) return null;

  const audit = snapshot.audit_trace;
  const fx = snapshot.meta.fx_calibration;

  const auditRows: Array<[string, string]> = [
    [t("evidence.specVersion"), audit.spec_version],
    [t("evidence.bootstrapB"), String(audit.bootstrap_B)],
    [t("evidence.bootstrapSeed"), String(audit.bootstrap_seed)],
    [t("evidence.blockLengthL"), audit.block_length_L !== null ? String(audit.block_length_L) : "—"],
    [t("evidence.wlsHalfLife"), formatNumber(audit.wls_half_life_days, 1)],
    [t("evidence.mbbWeighting"), audit.mbb_weighting ?? "—"],
    [t("evidence.mbbNEff"), formatNumber(audit.mbb_n_eff, 2)],
    [t("evidence.mbbNEffNp"), formatNumber(audit.mbb_n_eff_np, 2)],
    [t("evidence.mbbDofScale"), formatNumber(audit.mbb_dof_scale, 3)],
    [t("evidence.mbbHistLen"), audit.mbb_hist_level_length !== null ? String(audit.mbb_hist_level_length) : "—"],
    [t("evidence.mbbResidualMean"), formatScientific(audit.mbb_residual_mean_after_centering, 2)],
    [t("evidence.nonPromoDays"), String(audit.non_promo_days_used)],
    [t("evidence.promoDays"), String(audit.promo_days_used)],
    [t("evidence.promoMult"), formatNumber(audit.promo_multiplier_used, 3)],
    [t("evidence.promoSource"), t(`enums.promoSource.${audit.promo_multiplier_source}`)],
    [t("evidence.wlsSlopeRaw"), formatNumber(audit.wls_slope_raw, 3)],
    [t("evidence.wlsSlopeClipped"), formatNumber(audit.wls_slope_clipped, 3)],
    [t("evidence.slopeMaxCap"), formatNumber(audit.slope_max_cap, 3)],
    [t("evidence.fxRate"), formatNumber(fx.rate_local_per_ad, 2)],
    [t("evidence.fxMethod"), t(`enums.fxMethod.${fx.method}`)],
    [t("evidence.fxDays"), String(fx.valid_days_used)],
  ];

  return (
    <div className="fixed inset-0 z-50 flex justify-end">
      {/* Backdrop */}
      <div
        className="absolute inset-0 bg-black/30 backdrop-blur-[2px]"
        onClick={onClose}
        aria-hidden="true"
      />

      {/* Drawer Panel */}
      <aside
        role="dialog"
        aria-modal="true"
        aria-labelledby="evidence-drawer-title"
        className="relative z-10 flex h-full w-full max-w-2xl flex-col border-l border-[#EAE9EC] bg-[#FFFFFF] shadow-2xl"
      >
        {/* Header */}
        <div className="flex items-start justify-between gap-4 border-b border-[#EAE9EC] px-6 py-5">
          <div>
            <span className="ledgerix-micro-label">{t("policyBar.methodology")}</span>
            <h2
              id="evidence-drawer-title"
              className="mt-1 text-[20px] font-semibold tracking-[-0.02em] text-[#000000]"
            >
              {t("evidence.drawerTitle")}
            </h2>
            <p className="mt-0.5 text-[12.5px] text-[#6E6E73]">
              {t("evidence.drawerSubtitle")}
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-full border border-[#EAE9EC] p-2 text-[#3A3A3C] transition-colors hover:bg-[#F5F5F7]"
            aria-label={t("evidence.close")}
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Scrollable Content */}
        <div className="flex-1 space-y-6 overflow-y-auto px-6 py-5">
          {/* Backtest Section */}
          {backtest && (
            <section className="space-y-4">
              <div>
                <h3 className="text-[15px] font-semibold tracking-[-0.01em] text-[#000000]">
                  {t("evidence.backtestSection")}
                </h3>
                <p className="mt-0.5 text-[12px] text-[#6E6E73]">
                  {t("evidence.backtestPeriod", {
                    year: backtest.year,
                    month: String(backtest.month).padStart(2, "0"),
                    currency: backtest.display_currency,
                  })}
                </p>
              </div>

              {/* F2 Hairline Line Backtest Error Chart */}
              <div className="rounded-2xl border border-[#EAE9EC] bg-[#FAFAFB] p-4">
                <div className="mb-1 flex items-baseline justify-between gap-2">
                  <span className="ledgerix-micro-label">{t("evidence.errorChartTitle")}</span>
                  <span className="text-[11px] text-[#71717A]">{t("evidence.errorChartSubtitle")}</span>
                </div>
                <F2HairlineLineChart results={backtest.origin_results} />
              </div>

              {/* KPI Comparison Table */}
              <div className="overflow-hidden rounded-2xl border border-[#EAE9EC]">
                <table className="w-full text-left text-[12.5px]">
                  <thead className="bg-[#F5F5F7] text-[10.5px] font-semibold uppercase tracking-[0.06em] text-[#71717A]">
                    <tr>
                      <th className="px-4 py-2.5">{t("evidence.colModel")}</th>
                      <th className="px-4 py-2.5 text-right">{t("evidence.colOrigins")}</th>
                      <th className="px-4 py-2.5 text-right">{t("evidence.colMae")}</th>
                      <th className="px-4 py-2.5 text-right">{t("evidence.colRmse")}</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#EAE9EC] tabular-nums">
                    {MODEL_ORDER.map((mk) => {
                      const row = backtest.summary[mk];
                      const isProp = mk === "proposed";
                      return (
                        <tr
                          key={mk}
                          style={isProp ? { backgroundColor: CUSTOM.HERO_SOFT_BG } : undefined}
                        >
                          <td className={`px-4 py-2.5 ${isProp ? "font-semibold text-[#000000]" : "text-[#3A3A3C]"}`}>
                            {t(`enums.model.${mk}`)}
                          </td>
                          <td className="px-4 py-2.5 text-right text-[#6E6E73]">
                            {row?.n_origins ?? 0}
                          </td>
                          <td className={`px-4 py-2.5 text-right ${isProp ? "font-semibold text-[#000000]" : "text-[#3A3A3C]"}`}>
                            {formatNumber(row?.mae_pp, 2)}
                          </td>
                          <td className={`px-4 py-2.5 text-right ${isProp ? "font-semibold text-[#000000]" : "text-[#3A3A3C]"}`}>
                            {formatNumber(row?.rmse_pp, 2)}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>

              <div className="space-y-1 text-[11.5px] text-[#6E6E73]">
                <div>
                  {t("evidence.commonOriginsNote", {
                    count: backtest.evaluated_non_l0_origins.length,
                    list: backtest.evaluated_non_l0_origins.map((d) => `D${d}`).join(", ") || "—",
                  })}
                </div>
                <div>
                  {backtest.l0_trigger_origins.length > 0
                    ? t("evidence.l0OriginsNote", {
                        list: backtest.l0_trigger_origins.map((d) => `D${d}`).join(", "),
                      })
                    : t("evidence.l0OriginsNone")}
                </div>
              </div>
            </section>
          )}

          {/* Technical Audit Trace */}
          <section className="space-y-3">
            <h3 className="text-[15px] font-semibold tracking-[-0.01em] text-[#000000]">
              {t("evidence.auditSection")}
            </h3>
            <div className="grid grid-cols-1 gap-x-6 gap-y-2 rounded-2xl border border-[#EAE9EC] bg-[#FAFAFB] p-4 sm:grid-cols-2">
              {auditRows.map(([label, value]) => (
                <div
                  key={label}
                  className="flex items-baseline justify-between gap-2 border-b border-[#EAE9EC] pb-1.5 last:border-b-0"
                >
                  <span className="text-[11.5px] text-[#6E6E73]">{label}</span>
                  <span className="font-mono text-[11.5px] font-medium text-[#000000] tabular-nums">
                    {value}
                  </span>
                </div>
              ))}
            </div>
          </section>

          {/* Concise Honest Methodology Caveats */}
          <section
            className="space-y-2 rounded-2xl border p-4"
            style={{
              backgroundColor: CUSTOM.CAUTION_BG,
              borderColor: CUSTOM.CAUTION_BORDER,
              color: CUSTOM.CAUTION_INK,
            }}
          >
            <div className="flex items-center gap-2 text-[12.5px] font-semibold">
              <AlertTriangle className="h-4 w-4 shrink-0" />
              <span>{t("evidence.caveatsSection")}</span>
            </div>
            <ul className="list-disc space-y-1.5 pl-5 text-[11.5px] leading-relaxed">
              <li>{t("evidence.caveatSingleStore")}</li>
              <li>{t("evidence.caveatTransition")}</li>
              <li>{t("evidence.caveatEndogeneity")}</li>
            </ul>
          </section>
        </div>
      </aside>
    </div>
  );
}
