import { useCallback, useEffect, useState } from "react";

type Theme = "dark" | "light";

function readStored(): Theme {
  return (localStorage.getItem("theme") as Theme) === "light" ? "light" : "dark";
}

export function useTheme() {
  const [value, setValue] = useState<Theme>(() => readStored());

  useEffect(() => {
    document.documentElement.dataset.theme = value;
    localStorage.setItem("theme", value);
  }, [value]);

  const toggle = useCallback(() => {
    setValue((v) => (v === "dark" ? "light" : "dark"));
  }, []);

  return { value, toggle };
}
