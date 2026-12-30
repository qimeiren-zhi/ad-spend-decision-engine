import i18n from "i18next";
import { initReactI18next } from "react-i18next";
import en from "./locales/en.json";
import zh from "./locales/zh.json";

function syncDocumentLocale(lng: string) {
  if (typeof document === "undefined") return;
  const isZh = lng.startsWith("zh");
  document.documentElement.lang = isZh ? "zh-CN" : "en";
  document.title = i18n.t("app.title", { lng: isZh ? "zh" : "en" });
}

void i18n
  .use(initReactI18next)
  .init({
    resources: {
      en: { translation: en },
      zh: { translation: zh },
    },
    lng: "en",
    fallbackLng: "en",
    interpolation: {
      escapeValue: false,
    },
  })
  .then(() => {
    syncDocumentLocale(i18n.language);
  });

i18n.on("languageChanged", (lng) => {
  syncDocumentLocale(lng);
});

export default i18n;
