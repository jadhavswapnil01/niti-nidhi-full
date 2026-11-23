import { useEffect, useState } from 'react';
import { ChevronLeft, ChevronRight, Download, ExternalLink, FileText } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog';

export interface PreviewFile {
  url: string;
  type?: string | null; // e.g. image/jpeg, application/pdf
  name?: string;
}

// Chrome on Android (and some other phone browsers) cannot show a PDF inside a page: offer to open it instead
const canShowPdf = typeof navigator === 'undefined' || (navigator as Navigator & { pdfViewerEnabled?: boolean }).pdfViewerEnabled !== false;

const kindOf = (f: PreviewFile) => {
  const t = (f.type || '').toLowerCase();
  if (t.startsWith('image/') || /\.(jpe?g|png|webp|gif)(\?|$)/i.test(f.url)) return 'image';
  if (t === 'application/pdf' || /\.pdf(\?|$)/i.test(f.url)) return canShowPdf ? 'pdf' : 'pdf-open';
  return 'other';
};

// Photos and documents citizens sent, shown right where they belong (a complaint, a job application): photos large
// with next/previous, PDFs in a viewer, other files (Word) as a download. Links are signed and expire after hours.
export function FilePreview({ files, start = 0, title, open, onClose }: {
  files: PreviewFile[]; start?: number; title: string; open: boolean; onClose: () => void;
}) {
  const [i, setI] = useState(start);
  useEffect(() => { if (open) setI(start); }, [open, start]);
  const f = files[i];
  const many = files.length > 1;
  const kind = f ? kindOf(f) : 'other';

  useEffect(() => {
    if (!open || !many) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'ArrowRight') setI((n) => (n + 1) % files.length);
      if (e.key === 'ArrowLeft') setI((n) => (n - 1 + files.length) % files.length);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open, many, files.length]);

  return (
    <Dialog open={open} onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="flex max-h-[calc(100dvh-1rem)] w-[calc(100%-1rem)] max-w-4xl flex-col gap-3 sm:p-5">
        <DialogHeader>
          <DialogTitle className="truncate">{title}</DialogTitle>
          <DialogDescription>{many ? `${i + 1} of ${files.length}` : kind.startsWith('pdf') ? 'PDF document' : kind === 'image' ? 'Photo' : 'File'}</DialogDescription>
        </DialogHeader>
        {f && (
          <div className="relative flex min-h-0 flex-1 items-center justify-center overflow-hidden rounded-lg bg-muted/40">
            {kind === 'image' && <img src={f.url} alt={f.name || title} className="max-h-[70dvh] w-auto max-w-full object-contain" />}
            {kind === 'pdf' && <iframe src={f.url} title={f.name || title} className="h-[70dvh] w-full rounded-lg border-0 bg-white" />}
            {kind === 'pdf-open' && (
              <div className="flex flex-col items-center gap-3 p-10 text-center">
                <FileText className="h-12 w-12 text-muted-foreground" />
                <p className="text-sm text-muted-foreground">This browser cannot show a PDF inside the page. Open it in your PDF viewer.</p>
                <Button asChild><a href={f.url} target="_blank" rel="noreferrer"><ExternalLink className="mr-2 h-4 w-4" />Open PDF</a></Button>
              </div>
            )}
            {kind === 'other' && (
              <div className="flex flex-col items-center gap-3 p-10 text-center">
                <FileText className="h-12 w-12 text-muted-foreground" />
                <p className="text-sm text-muted-foreground">This kind of file (for example a Word document) cannot be shown here.</p>
                <Button asChild><a href={f.url} target="_blank" rel="noreferrer"><Download className="mr-2 h-4 w-4" />Download</a></Button>
              </div>
            )}
            {many && (
              <>
                <Button size="icon" variant="secondary" aria-label="Previous" className="absolute left-2 top-1/2 -translate-y-1/2 rounded-full shadow"
                  onClick={() => setI((n) => (n - 1 + files.length) % files.length)}><ChevronLeft className="h-5 w-5" /></Button>
                <Button size="icon" variant="secondary" aria-label="Next" className="absolute right-2 top-1/2 -translate-y-1/2 rounded-full shadow"
                  onClick={() => setI((n) => (n + 1) % files.length)}><ChevronRight className="h-5 w-5" /></Button>
              </>
            )}
          </div>
        )}
        {f && (kind === 'image' || kind === 'pdf') && (
          <div className="flex justify-end">
            <Button variant="outline" size="sm" asChild>
              <a href={f.url} target="_blank" rel="noreferrer"><ExternalLink className="mr-2 h-4 w-4" />Open in a new tab</a>
            </Button>
          </div>
        )}
      </DialogContent>
    </Dialog>
  );
}
