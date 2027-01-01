/// <reference types="vite/client" />

interface ImportMetaEnv {
  readonly VITE_MOCK?: string;
}

interface Window {
  /** Present when the page runs on the mock, so acceptance tests can cut the connection. */
  budMock?: import("./mock/backend").MockBackend;
}
