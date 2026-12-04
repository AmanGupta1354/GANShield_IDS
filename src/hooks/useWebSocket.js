import { useEffect, useState } from "react";
import { idsWebSocket } from "../services/websocket";

export function useWebSocket() {
  const [status, setStatus] = useState("disconnected");
  const [latestEvent, setLatestEvent] = useState(null);

  useEffect(() => {
    // State setters are stable, so the socket singleton connects once.
    const handleMessage = (data) => {
      if (data.type === "prediction") setLatestEvent(data.data);
    };
    idsWebSocket.connect(handleMessage, setStatus);
    return () => idsWebSocket.disconnect();
  }, []);

  return { status, latestEvent };
}
