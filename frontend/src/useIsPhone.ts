import { useEffect, useState } from "react";

const PHONE_QUERY = "(max-width: 639px)";

export function useIsPhone(): boolean {
  const [isPhone, setIsPhone] = useState<boolean>(() =>
    typeof window !== "undefined" ? window.matchMedia(PHONE_QUERY).matches : false
  );

  useEffect(() => {
    const media = window.matchMedia(PHONE_QUERY);
    const update = () => setIsPhone(media.matches);
    update();
    media.addEventListener("change", update);
    return () => media.removeEventListener("change", update);
  }, []);

  return isPhone;
}
