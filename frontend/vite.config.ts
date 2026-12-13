import { fileURLToPath, URL } from "node:url";
import { readdirSync, readFileSync } from "node:fs";
import vue from "@vitejs/plugin-vue";
import { defineConfig, loadEnv } from "vite";

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, fileURLToPath(new URL("..", import.meta.url)), "");
  return {
    plugins: [
      vue(),
      {
        name: "pdf-reader-resources",
        apply: "build",
        generateBundle() {
          for (const folder of ["cmaps", "standard_fonts", "wasm", "iccs"]) {
            const dir = new URL(
              "./node_modules/pdfjs-dist/" + folder + "/",
              import.meta.url,
            );
            for (const file of readdirSync(dir)) {
              this.emitFile({
                type: "asset",
                fileName: "pdf-assets/" + folder + "/" + file,
                source: readFileSync(new URL(file, dir)),
              });
            }
          }
        },
      },
    ],
    // The deployment nginx image only serves .js as JavaScript modules.
    build: {
      rollupOptions: {
        output: {
          assetFileNames: ({ names }) =>
            names.some((name) => name.endsWith("pdf.worker.min.mjs"))
              ? "assets/[name]-[hash].js"
              : "assets/[name]-[hash][extname]",
        },
      },
    },
    envDir: "..",
    server: {
      port: 5173,
      strictPort: true,
      proxy: {
        "/api": {
          target: env.VITE_API_PROXY_TARGET || "http://127.0.0.1:8000",
        },
      },
    },
  };
});
