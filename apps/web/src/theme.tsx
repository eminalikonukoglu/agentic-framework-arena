import React, { createContext, useContext, useEffect, useMemo, useState } from "react";

export type ThemeName = "dark" | "light";

export interface Palette {
  bg: string;
  panel: string;
  panelAlt: string;
  line: string;
  lineSubtle: string;
  muted: string;
  subtle: string;
  text: string;
  cyan: string;
  blue: string;
  green: string;
  purple: string;
  amber: string;
  red: string;
}

export const PALETTES: Record<ThemeName, Palette> = {
  // Lumen · koyu (Material 3 dark tonal paleti)
  dark: {
    bg: "#17181B",
    panel: "#2D2E31",
    panelAlt: "#35363A",
    line: "#3C4043",
    lineSubtle: "#303134",
    muted: "#9AA0A6",
    // E7: koyu paletin subtle (en soluk metin) tonu koyu zeminde kontrast için ≈#9AA0A6'ya yükseltildi
    // (theme.css'teki --text-muted düzeltmesiyle aynı değer; açık paletin subtle'si olduğu gibi kalır).
    subtle: "#9AA0A6",
    text: "#E8EAED",
    cyan: "#8AB4F8",
    blue: "#8AB4F8",
    green: "#81C995",
    purple: "#C58AF9",
    amber: "#FDD663",
    red: "#F28B82",
  },
  // Lumen · açık (Google Workspace / Material 3 light)
  light: {
    bg: "#F8F9FA",
    panel: "#ffffff",
    panelAlt: "#F1F3F4",
    line: "#DADCE0",
    lineSubtle: "#E8EAED",
    muted: "#5F6368",
    subtle: "#80868B",
    text: "#202124",
    cyan: "#1A73E8",
    blue: "#4285F4",
    green: "#188038",
    purple: "#A142F4",
    amber: "#F9AB00",
    red: "#D93025",
  },
};

const STORAGE_KEY = "arena-theme";

function readInitialTheme(): ThemeName {
  try {
    const stored = localStorage.getItem(STORAGE_KEY);
    if (stored === "dark" || stored === "light") return stored;
  } catch {
    /* localStorage erişilemezse varsayılan */
  }
  // Lumen açık temayla başla
  return "light";
}

// Modül seviyesinde güncel tema; THEME getter'ları (mockData) buradan okur.
let currentTheme: ThemeName = readInitialTheme();

export function getThemeName(): ThemeName {
  return currentTheme;
}

export function getPalette(): Palette {
  return PALETTES[currentTheme];
}

/**
 * Temayı BELGEYE senkron uygular: modül değişkeni ile data-theme özniteliği,
 * tema değişikliğinin tetiklediği render BAŞLAMADAN güncellenir. Böylece o
 * render geçişi THEME getter'larında yeni paleti görür; eskiden olduğu gibi
 * "bir kare bayat palet" boyanıp (koyu çerçeve + açık palet satırları = beyaz
 * piller içinde okunmayan metinler) sonsuza kadar öyle kalması engellenir.
 */
function applyThemeDocument(t: ThemeName) {
  currentTheme = t;
  document.documentElement.dataset.theme = t;
  try {
    localStorage.setItem(STORAGE_KEY, t);
  } catch {
    /* yoksay */
  }
}

// İlk boyamadan ÖNCE data-theme kurulu olsun: :root varsayılanları koyu palettir;
// localStorage'da açık tema varsa ilk karede koyu çerçeve + açık içerik uyuşmazlığı (FOUC) olmasın.
applyThemeDocument(currentTheme);

interface ThemeContextValue {
  theme: ThemeName;
  setTheme: (t: ThemeName) => void;
  toggleTheme: () => void;
}

const ThemeContext = createContext<ThemeContextValue>({
  theme: "light",
  setTheme: () => {},
  toggleTheme: () => {},
});

export function ThemeProvider({ children }: { children: React.ReactNode }) {
  const [theme, setThemeState] = useState<ThemeName>(() => currentTheme);

  // Tema değişimi SENKRON uygulanır: setThemeState'in tetiklediği render
  // başlamadan currentTheme + data-theme güncel olur; bayat palet karesi oluşmaz.
  const setTheme = (t: ThemeName) => {
    if (currentTheme !== t) applyThemeDocument(t);
    else document.documentElement.dataset.theme = t;
    setThemeState(t);
  };

  const toggleTheme = () => setTheme(theme === "dark" ? "light" : "dark");

  // Başka bir sekmede tema değişirse bu sekmeyi de senkron tut.
  useEffect(() => {
    const onStorage = (e: StorageEvent) => {
      if (e.key === STORAGE_KEY && (e.newValue === "dark" || e.newValue === "light")) {
        applyThemeDocument(e.newValue);
        setThemeState(e.newValue);
      }
    };
    window.addEventListener("storage", onStorage);
    return () => window.removeEventListener("storage", onStorage);
  }, []);

  const value = useMemo<ThemeContextValue>(
    () => ({
      theme,
      setTheme,
      toggleTheme,
    }),
    [theme]
  );

  return <ThemeContext.Provider value={value}>{children}</ThemeContext.Provider>;
}

export function useTheme(): ThemeContextValue {
  return useContext(ThemeContext);
}
