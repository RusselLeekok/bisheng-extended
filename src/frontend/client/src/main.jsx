import 'regenerator-runtime/runtime';
import { createRoot } from 'react-dom/client';
import { loadBrandConfig } from './config/loadBrandConfig';
import './style.css';
import './mobile.css';
import './vditor.css';

async function bootstrap() {
  await loadBrandConfig();
  await import('./locales/i18n');
  const [{ default: App }, { ApiErrorBoundaryProvider }] = await Promise.all([
    import('./App'),
    import('./hooks/ApiErrorBoundaryContext'),
  ]);

  const container = document.getElementById('root');
  const root = createRoot(container);

  root.render(
    <ApiErrorBoundaryProvider>
      <App />
    </ApiErrorBoundaryProvider>,
  );
}

bootstrap();
