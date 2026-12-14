import { fileURLToPath } from "node:url";

export default {
  root: fileURLToPath(new URL("../../frontend/", import.meta.url)),
  test: {
    include: ["../tests/contract/http.test.mjs"],
    environment: "node",
    globals: true,
  },
};
