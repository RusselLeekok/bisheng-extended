export { };

declare global {
  interface Window {
    BRAND_CONFIG?: {
      remoteConfig?: {
        enabled?: boolean;
        endpoint?: string;
        key?: string;
      };
      brandName?: { zh?: string; en?: string; ja?: string };
      linsightAgentName?: { zh?: string; en?: string; ja?: string };
      linsightFullName?: { zh?: string; en?: string; ja?: string };
      loadingIcon?: string;
      loadingAnimation?: string;
      logos?: {
        favicon?: string;
      };
      links?: {
        github?: string;
        docs?: string;
      };
      version?: {
        show?: boolean;
        prefix?: string;
        label?: string;
      };
      text?: {
        watermark?: string;
        docTitle?: string;
      };
    };
  }
}
