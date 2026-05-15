import { defaultShareTheme, getShareThemeStyle, ShareTheme } from '@/components/bs-comp/chatComponent/shareTheme';
import { Alert, AlertDescription } from '@/components/bs-ui/alert';
import { Button } from '@/components/bs-ui/button';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/bs-ui/card';
import Skeleton from '@/components/bs-ui/skeleton';
import { useToast } from '@/components/bs-ui/toast/use-toast';
import { getShareThemeApi, saveShareThemeApi, ShareThemeResourceType } from '@/controllers/API/shareTheme';
import { copyText } from '@/utils';
import { Check, Clipboard, Info, Loader2, Save } from 'lucide-react';
import { useEffect, useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useParams } from 'react-router-dom';
import { Prism as SyntaxHighlighter } from 'react-syntax-highlighter';
import { oneDark } from 'react-syntax-highlighter/dist/cjs/styles/prism';
import ShareThemeConfig from './ShareThemeConfig';

const BrowserSkeleton = ({ size = '', theme = defaultShareTheme }: { size?: string; theme?: ShareTheme }) => {
  const previewStyle = getShareThemeStyle(theme);

  return (
    <div className="mx-auto max-w-lg rounded-lg p-4">
      <div
        className="overflow-hidden rounded-lg border border-border shadow-sm"
        style={{ background: previewStyle['--share-bg'] || '#fff' }}
      >
        <div className="flex items-center justify-between bg-accent p-2">
          <div className="flex items-center space-x-2">
            <Skeleton className="h-4 w-4 rounded-full" />
            <Skeleton className="h-4 w-4 rounded-full" />
            <Skeleton className="h-4 w-4 rounded-full" />
          </div>
          <Skeleton className="h-4 w-1/2 rounded" />
          <Skeleton className="h-4 w-4 rounded" />
        </div>

        {size ? (
          <div className="flex min-h-[270px] items-end justify-end p-4">
            <div
              className="w-[220px] space-y-3 rounded-lg border p-4 shadow-sm"
              style={{ color: previewStyle['--share-text'], fontSize: previewStyle['--share-font-size'] }}
            >
              <p className="font-medium leading-5">主题演示</p>
              <div
                className="rounded-xl p-3 leading-6"
                style={{ background: previewStyle['--share-bot-bubble'] || '#F5F6F8' }}
              >
                助手/工作流回复会使用这里的气泡颜色，并展示你设置的字体颜色和字号。
              </div>
              <div className="flex items-center">
                <div
                  className="rounded-xl px-3 py-2 leading-5"
                  style={{ background: previewStyle['--share-user-bubble'] || '#EEF2FF' }}
                >
                  用户消息
                </div>
                <Skeleton className="ml-2 h-6 w-16 rounded" />
              </div>
            </div>
          </div>
        ) : (
          <div className="min-h-[300px] p-4">
            <div
              className="space-y-4 rounded-lg border border-border bg-white/20 p-4 shadow-sm"
              style={{ color: previewStyle['--share-text'], fontSize: previewStyle['--share-font-size'] }}
            >
              <p className="font-medium leading-6">主题演示</p>
              <div
                className="rounded-2xl p-4 leading-7"
                style={{ background: previewStyle['--share-bot-bubble'] || '#F5F6F8' }}
              >
                助手/工作流回复会使用这里的气泡颜色，并展示你设置的字体颜色和字号。
              </div>
              <div className="flex items-center">
                <div
                  className="rounded-2xl px-4 py-3 leading-6"
                  style={{ background: previewStyle['--share-user-bubble'] || '#EEF2FF' }}
                >
                  用户消息也会同步预览
                </div>
                <Skeleton className="ml-2 h-8 w-16 rounded" />
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  );
};

const enum API_TYPE {
  ASSISTANT = 'assistant',
  SKILL = 'skill',
  FLOW = 'flow',
}

const getResourceType = (type: string): ShareThemeResourceType => {
  if (type === API_TYPE.FLOW) return 'flow';
  if (type === API_TYPE.ASSISTANT) return 'assistant';
  return 'skill';
};

const ChatLink = ({ type, noLogin = false }: { type: string; noLogin?: boolean }) => {
  const [isCopied, setIsCopied] = useState<boolean>(false);
  const [embed, setEmbed] = useState(false);
  const [shareTheme, setShareTheme] = useState<ShareTheme>({ ...defaultShareTheme });
  const [themeLoading, setThemeLoading] = useState(false);
  const [themeSaving, setThemeSaving] = useState(false);
  const { t } = useTranslation();
  const { toast } = useToast();
  const { id = '' } = useParams();

  const resourceType = useMemo(() => getResourceType(type), [type]);

  useEffect(() => {
    if (!id) return;

    let active = true;
    setThemeLoading(true);
    getShareThemeApi(resourceType, id)
      .then((res) => {
        if (!active) return;
        setShareTheme({ ...defaultShareTheme, ...(res?.theme || {}) });
      })
      .catch(() => {
        if (active) setShareTheme({ ...defaultShareTheme });
      })
      .finally(() => {
        if (active) setThemeLoading(false);
      });

    return () => {
      active = false;
    };
  }, [id, resourceType]);

  const copyToClipboard = (code: string) => {
    setIsCopied(true);
    copyText(code).then(() => {
      setTimeout(() => {
        setIsCopied(false);
      }, 2000);
    });
  };

  const saveTheme = async () => {
    if (!id) return;
    setThemeSaving(true);
    try {
      const res = await saveShareThemeApi(resourceType, id, shareTheme);
      setShareTheme({ ...defaultShareTheme, ...(res?.theme || {}) });
      toast({ description: '主题已保存' });
    } finally {
      setThemeSaving(false);
    }
  };

  const url = useMemo(() => {
    const loginUrl = `${location.origin}${__APP_ENV__.BASE_URL}/chat/${type}/auth/${id}`;
    const noLoginUrl = `${location.origin}${__APP_ENV__.BASE_URL}/chat/${type === API_TYPE.SKILL ? '' : type + '/'}${id}`;
    return noLogin ? noLoginUrl : loginUrl;
  }, [id, noLogin, type]);

  const embedCode = useMemo(() => {
    if (embed) return `<script
  src="${location.origin}/iframe.js"
  id="chatbot-iframe-script"
  data-bot-src="${url}"
  data-drag="true"
  data-open-icon="${location.origin}/assets/user.png"
  data-close-icon="${location.origin}/logo-small-dark.png"
  defer
></script>
<script>console.log("chat ready")</script>
`;

    return `<iframe
  src="${url}"
  style="width: 100%; height: 100%; min-height: 700px"
  frameborder="0"
  allow="fullscreen;clipboard-write">
</iframe>`;
  }, [embed, url]);

  return (
    <section className="max-w-[1600px] pb-20">
      <Alert className="mb-4">
        <Info className="h-4 w-4" />
        <AlertDescription className="mt-0.5">
          {noLogin ? t('api.noLoginLinkDescription') : t('api.loginLinkDescription')}
        </AlertDescription>
      </Alert>

      <h3 className="mb-2 mt-8 text-lg font-bold">分享页主题</h3>
      <Card className="mb-4">
        <CardContent className="grid gap-6 pt-6 lg:grid-cols-[minmax(320px,1fr)_minmax(360px,1fr)]">
          <div className="space-y-4">
            <ShareThemeConfig value={shareTheme} onChange={setShareTheme} />
            <div className="flex items-center gap-3">
              <Button onClick={saveTheme} disabled={themeLoading || themeSaving}>
                {themeSaving ? <Loader2 className="mr-1 size-4 animate-spin" /> : <Save className="mr-1 size-4" />}
                保存主题
              </Button>
              {themeLoading && <span className="text-sm text-muted-foreground">正在加载已保存主题...</span>}
            </div>
          </div>
          <div className="rounded-lg bg-muted/30 p-3">
            <p className="mb-2 text-sm font-medium text-foreground">主题演示</p>
            <BrowserSkeleton theme={shareTheme} />
          </div>
        </CardContent>
      </Card>

      <h3 className="mb-2 mt-8 text-lg font-bold">{t('api.publishAsStandalonePage')}</h3>
      <Card className="mb-4">
        <CardHeader className="pb-0 pt-2">
          <CardTitle className="flex items-center justify-between">
            <p>{t('api.copyLinkToBrowser')}</p>
            <button
              className="flex items-center gap-1.5 rounded bg-none p-1 text-xs text-gray-500 dark:text-gray-300"
              onClick={() => copyToClipboard(url)}
            >
              {isCopied ? <Check size={18} /> : <Clipboard size={15} />}
            </button>
          </CardTitle>
        </CardHeader>
        <CardContent>
          <SyntaxHighlighter className="custom-scroll w-full overflow-auto" language="javascript" style={oneDark}>
            {url}
          </SyntaxHighlighter>
        </CardContent>
      </Card>

      <h3 className="mb-2 mt-8 text-lg font-bold">{t('api.embedIntoWebsite')}</h3>
      <div className="mb-4 flex gap-2">
        <Card
          className={`w-1/2 cursor-pointer border-2 dark:bg-[#111] ${embed ? '' : 'border-primary hover:border-primary dark:hover:border-primary'}`}
          onClick={() => setEmbed(false)}
        >
          <CardHeader className="pb-0 pt-2">
            <CardTitle>{t('api.styleOne')}</CardTitle>
          </CardHeader>
          <CardContent>
            <BrowserSkeleton theme={shareTheme} />
          </CardContent>
        </Card>
        <Card
          className={`w-1/2 cursor-pointer border-2 dark:bg-[#111] ${embed ? 'border-primary hover:border-primary dark:hover:border-primary' : ''}`}
          onClick={() => setEmbed(true)}
        >
          <CardHeader className="pb-0 pt-2">
            <CardTitle>{t('api.styleTwo')}</CardTitle>
          </CardHeader>
          <CardContent>
            <BrowserSkeleton size="small" theme={shareTheme} />
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader className="pb-0 pt-2">
          <CardTitle className="flex items-center justify-between">
            <p>{t('api.embedCodeDescription')}</p>
            <button
              className="flex items-center gap-1.5 rounded bg-none p-1 text-xs text-gray-500 dark:text-gray-300"
              onClick={() => copyToClipboard(embedCode)}
            >
              {isCopied ? <Check size={18} /> : <Clipboard size={15} />}
            </button>
          </CardTitle>
        </CardHeader>
        <CardContent>
          <SyntaxHighlighter className="custom-scroll w-full overflow-auto" language="javascript" style={oneDark}>
            {embedCode}
          </SyntaxHighlighter>
        </CardContent>
      </Card>
    </section>
  );
};

export default ChatLink;
