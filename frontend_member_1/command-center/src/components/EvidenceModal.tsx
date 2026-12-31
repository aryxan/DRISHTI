import { useEffect, useRef } from 'react';
import { Film, X } from 'lucide-react';

export interface EvidencePreview {
  url: string;
  title: string;
  mimeType: string;
  converted: boolean;
}

export function EvidenceModal({ media, onClose }: { media: EvidencePreview; onClose: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const node = dialog.current!;
    node.showModal();
    return () => node.close();
  }, []);
  return (
    <dialog ref={dialog} onCancel={onClose} aria-label="Evidence viewer"
      className="m-auto bg-white text-slate-900 rounded-xl w-[min(94vw,960px)] p-5 backdrop:bg-black/75">
      <div className="flex items-center gap-3 mb-4">
        <Film size={20} />
        <h2 className="font-semibold flex-1">{media.title}</h2>
        <button type="button" aria-label="Close evidence" onClick={onClose} className="cursor-pointer p-2"><X size={18} /></button>
      </div>
      {media.mimeType.startsWith('image/') ?
        <img src={media.url} referrerPolicy="no-referrer" alt={media.title} className="w-full max-h-[70vh] object-contain" /> :
        <video src={media.url} controls autoPlay playsInline className="w-full max-h-[70vh] bg-black" />}
      {media.converted && <p className="mt-3 text-sm">Compatibility preview · Video only · Original file unchanged</p>}
    </dialog>
  );
}
