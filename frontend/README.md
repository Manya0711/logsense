# LogSense frontend

React 19 + Vite single-page app. See the [project README](../README.md) for setup.

```
npm install
npm run dev      # http://localhost:5173, proxies /api to http://localhost:8000 (override with VITE_PROXY_TARGET)
npm run lint
npm test
npm run build    # static files in dist/, served by nginx in the Docker image
```
