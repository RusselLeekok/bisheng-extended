import ReactDOM from "react-dom/client";
import { loadBrandConfig } from "./config/loadBrandConfig";
// @ts-ignore
import "./style/index.css";
// @ts-ignore
import "./style/applies.css";
// @ts-ignore
import "./style/classes.css";
// @ts-ignore
import "./style/markdown.css";
import { QueryClient, QueryClientProvider } from "react-query";

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      refetchOnWindowFocus: false,
      refetchOnMount: false,
      retry: 0
    }
  }
})

async function bootstrap() {
  await loadBrandConfig();
  await import("./i18n");
  const [{ default: App }, { default: ContextWrapper }, { default: reportWebVitals }] = await Promise.all([
    import("./App"),
    import("./contexts"),
    import("./reportWebVitals")
  ]);

  const root = ReactDOM.createRoot(
    document.getElementById("root") as HTMLElement
  );

  root.render(
    <QueryClientProvider client={queryClient}>
      <ContextWrapper>
        <App />
      </ContextWrapper>
    </QueryClientProvider>
  );
  reportWebVitals();
}

bootstrap();
