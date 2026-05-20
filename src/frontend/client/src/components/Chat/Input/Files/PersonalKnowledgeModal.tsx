import { Maximize2, Minimize2, X } from 'lucide-react';
import { useState } from 'react';
import { OGDialog, OGDialogContent, OGDialogTitle } from '~/components';
import { useLocalize } from '~/hooks';
import { cn } from '~/utils';

export default function PersonalKnowledgeModal({ open, onOpenChange }) {
  const localize = useLocalize();
  const [fullscreen, setFullscreen] = useState(false);

  return (
    <OGDialog open={open} onOpenChange={onOpenChange}>
      <OGDialogContent
        showCloseButton={false}
        className={cn(
          'flex flex-col gap-0 overflow-hidden border-border-light bg-surface-primary p-0 text-text-primary shadow-2xl',
          fullscreen
            ? 'h-screen max-h-screen w-screen max-w-none rounded-none'
            : 'h-[82vh] w-[88vw] max-w-[1440px] rounded-2xl',
        )}
      >
        <div className="flex h-12 shrink-0 items-center justify-between border-b border-border-light px-4">
          <OGDialogTitle className="text-base font-semibold">
            {localize('com_nav_personal_knowledge')}
          </OGDialogTitle>
          <div className="flex items-center gap-1">
            <button
              type="button"
              className="flex size-8 items-center justify-center rounded-md text-text-secondary hover:bg-surface-hover hover:text-text-primary"
              onClick={() => setFullscreen((value) => !value)}
              aria-label={fullscreen ? 'Exit fullscreen' : 'Enter fullscreen'}
              title={fullscreen ? 'Exit fullscreen' : 'Enter fullscreen'}
            >
              {fullscreen ? <Minimize2 size={16} /> : <Maximize2 size={16} />}
            </button>
            <button
              type="button"
              className="flex size-8 items-center justify-center rounded-md text-text-secondary hover:bg-surface-hover hover:text-text-primary"
              onClick={() => onOpenChange(false)}
              aria-label="Close"
              title="Close"
            >
              <X size={16} />
            </button>
          </div>
        </div>
        <iframe
          title="personal knowledge"
          src="/personal-knowledge?embed=1"
          className="min-h-0 flex-1 border-0 bg-white"
        />
      </OGDialogContent>
    </OGDialog>
  );
}
