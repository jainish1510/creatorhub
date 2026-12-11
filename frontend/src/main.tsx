import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import React from "react";
import ReactDOM from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import App from "./App";
import "./index.css";
import { connectEvents } from "./lib/events";
import { useApp } from "./stores/app";

const qc = new QueryClient({ defaultOptions: { queries: { staleTime: 5000, retry: 1, refetchOnWindowFocus: false } } });
document.documentElement.dataset.theme = useApp.getState().theme;
connectEvents(qc);
ReactDOM.createRoot(document.getElementById("root")!).render(<QueryClientProvider client={qc}><BrowserRouter><App /></BrowserRouter></QueryClientProvider>);
