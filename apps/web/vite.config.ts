import type { ServerResponse } from "node:http";
import { Socket } from "node:net";
import { defineConfig, type ProxyOptions } from "vite";
import react from "@vitejs/plugin-react";

const apiTarget = process.env.ARENA_API_URL ?? "http://127.0.0.1:8080";

// Upstream (Arena API) öldüğünde istek askıda kalmadan anlamlı bir 502 dönsün.
// headersSent sonrası gövde yazılamaz; o durumda yalnızca yanıt kapatılır.
const attachProxyErrorHandler: ProxyOptions["configure"] = (proxy) => {
  proxy.on("error", (err, _req, res) => {
    if (res instanceof Socket) {
      res.destroy(); // ham soket: yanıt gövdesi yazılamaz
      return;
    }
    const response = res as ServerResponse | undefined;
    if (!response || response.writableEnded) return;
    if (!response.headersSent) {
      response.writeHead(502, { "Content-Type": "application/json; charset=utf-8" });
    }
    response.end(
      JSON.stringify({
        code: "API_UNREACHABLE",
        message: "Arena API'sine ulaşılamadı (proxy).",
        detail: err?.message ?? String(err ?? "bilinmeyen hata"),
      }),
    );
  });
};

const proxyToApi = (target: string): ProxyOptions => ({
  target,
  configure: attachProxyErrorHandler,
});

export default defineConfig({
  plugins: [react()],
  server: {
    host: "127.0.0.1",
    port: 3000,
    proxy: {
      "/v1": proxyToApi(apiTarget),
      // Kenar çubuğundaki canlı sağlık noktası /healthz'i yoklar; bu yol da API'ye yönlenmeli.
      "/healthz": proxyToApi(apiTarget),
    },
  },
});
