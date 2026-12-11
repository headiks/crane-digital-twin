import { useEffect, useRef, useState, useCallback } from "react";
import type { Layout } from "./types";

export function useSocket<T>() {
  // Даёт компоненту состояние WebSocket, последнюю телеметрию и функцию отправки.
  const [data, setData] = useState<T | null>(null);
  const [connected, setConnected] = useState(false);
  const [error, setError] = useState("");
  const socket = useRef<WebSocket | null>(null);
  useEffect(() => {
    // После ухода со страницы больше не переподключаемся.
    let disposed = false,
      timer: ReturnType<typeof setTimeout>;
    function connect() {
      // Подключается к WebSocket backend на том же адресе, где открыт интерфейс.
      if (disposed) return;
      let protocol = "ws";
      if (location.protocol === "https:") {
        protocol = "wss";
      }
      const address = protocol + "://" + location.host + "/ws";
      const ws = new WebSocket(address);
      socket.current = ws;
      ws.onopen = () => setConnected(true);
      ws.onmessage = (e) => {
        try {
          const value = JSON.parse(e.data);
          // Сервер присылает либо состояние, либо текст ошибки.
          if (value.error) {
            setError(value.error);
          } else {
            setData(value);
          }
        } catch {
          setError("Не удалось прочитать сообщение сервера");
        }
      };
      ws.onerror = () => {
        ws.close();
      };
      ws.onclose = () => {
        setConnected(false);
        // Если связь пропала, пробуем ещё раз через секунду.
        if (!disposed) {
          timer = setTimeout(connect, 1000);
        }
      };
    }
    connect();
    return () => {
      disposed = true;
      clearTimeout(timer);
      if (socket.current) {
        socket.current.close();
      }
    };
  }, []);
  const send = useCallback((message: unknown) => {
    // Пока соединение не открыто, отправлять команду некуда.
    if (socket.current) {
      if (socket.current.readyState === WebSocket.OPEN) {
        const text = JSON.stringify(message);
        socket.current.send(text);
      }
    }
  }, []);
  return { data, connected, error, setError, send };
}

export function useLayout() {
  // Загружает статическую геометрию цеха отдельно от потока телеметрии.
  // План цеха загружаем один раз при открытии страницы.
  const [layout, setLayout] = useState<Layout | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    fetch("/api/layout", { signal: controller.signal })
      .then((r) => {
        if (!r.ok) throw Error();
        return r.json();
      })
      .then(setLayout)
      .catch((e) => {
        if (e.name !== "AbortError")
          setError(
            "Не удалось загрузить план. Проверьте сервер и обновите страницу.",
          );
      });
    return () => controller.abort();
  }, []);
  return { layout, error };
}
