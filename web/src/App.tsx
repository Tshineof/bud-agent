import { useEffect, useMemo, useState } from "react";
import type { Backend } from "./api/client";
import { Store } from "./state/store";
import { Shell } from "./views/Shell";
import { TokenGate } from "./views/TokenGate";

const KEY = "bud.token";

/** Asks for a token if it needs one, then follows the session until the token stops working. */
export function App({ connect, needsToken, nativeToken }: { connect: (token: string) => Backend; needsToken: boolean; nativeToken?: string | null }) {
  const [token, setToken] = useState<string | null>(() => (needsToken ? nativeToken ?? localStorage.getItem(KEY) : ""));
  const [rejected, setRejected] = useState(false);
  const store = useMemo(() => {
    if (token === null) return null;
    return new Store(connect(token), () => {
      localStorage.removeItem(KEY);
      setRejected(true);
      setToken(null);
    });
  }, [token, connect]);
  useEffect(() => store?.start(), [store]);
  useEffect(() => store?.tasks.start(), [store]);
  useEffect(() => {
    if (!store) return;
    // A phone coming back online or to the foreground should not wait out the backoff.
    const wake = () => {
      if (document.visibilityState === "visible") store.wake();
    };
    window.addEventListener("online", wake);
    document.addEventListener("visibilitychange", wake);
    return () => {
      window.removeEventListener("online", wake);
      document.removeEventListener("visibilitychange", wake);
    };
  }, [store]);

  if (!store) {
    return (
      <TokenGate
        rejected={rejected}
        onToken={(value) => {
          localStorage.setItem(KEY, value);
          setRejected(false);
          setToken(value);
        }}
      />
    );
  }
  return <Shell store={store} />;
}
