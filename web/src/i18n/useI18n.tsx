import React, { createContext, useCallback, useContext } from "react";
import type { LanguageCode } from "../types";

interface I18nContextValue {
  lang: LanguageCode;
  tr: (key: string, ...args: Array<string | number>) => string;
}

const I18nContext = createContext<I18nContextValue>({
  lang: "vi",
  tr: (key, ...args) => formatTemplate(key, args),
});

function formatTemplate(text: string, args: Array<string | number>): string {
  if (!args.length) return text;
  return text.replace(/\{(\d+)\}/g, (_m, idx) => {
    const val = args[Number(idx)];
    return val === undefined ? `{${idx}}` : String(val);
  });
}

export const I18nProvider: React.FC<{
  lang: LanguageCode;
  translations: Record<string, { vi?: string }>;
  children: React.ReactNode;
}> = ({ lang, translations, children }) => {
  const tr = useCallback(
    (key: string, ...args: Array<string | number>) => {
      let resolved = key;
      if (lang !== "en") {
        const entry = translations[key];
        if (entry && entry[lang]) {
          resolved = entry[lang] || key;
        }
      }
      return formatTemplate(resolved, args);
    },
    [lang, translations]
  );

  return (
    <I18nContext.Provider value={{ lang, tr }}>
      {children}
    </I18nContext.Provider>
  );
};

export function useI18n() {
  return useContext(I18nContext);
}
