import base from "./vite.config";
export default { ...base, server: { host: "127.0.0.1", port: 5199, strictPort: true, proxy: { "/api": { target: "http://172.19.0.3:8010", changeOrigin: true } } } };
