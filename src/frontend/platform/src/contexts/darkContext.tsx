import { createContext, useEffect, useState } from "react";

type darkContextType = {
  dark: {};
  setDark: (newState: {}) => void;
};

const initialValue = {
  dark: {},
  setDark: () => { },
};

export const darkContext = createContext<darkContextType>(initialValue);

export function DarkProvider({ children }) {
  const isEmbed = window.location.search.includes("embed=1") || window.location.search.includes("embed=true");

  const [dark, setDark] = useState(
    isEmbed ? false : (JSON.parse(window.localStorage.getItem("isDark")) ?? false)
  );
  useEffect(() => {
    if (isEmbed) {
      document.getElementById("body").classList.remove("dark");
      return;
    }

    if (dark) {
      document.getElementById("body").classList.add("dark");
    } else {
      document.getElementById("body").classList.remove("dark");
    }
    window.localStorage.setItem("isDark", dark.toString());
  }, [dark, isEmbed]);
  return (
    <darkContext.Provider
      value={{
        dark,
        setDark,
      }}
    >
      {children}
    </darkContext.Provider>
  );
}
