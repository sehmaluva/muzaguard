import { useEffect, useState } from "react";
import { Eye } from "lucide-react";
import { AudioPlayerWidget } from "./AudioPlayerWidget";
import { api } from "../services/api";
import { IksMediaFile } from "../types";

interface ReportAttachmentProps {
  token: string;
  file: IksMediaFile;
  caption?: string;
  title?: string;
  onOpenImage: (src: string, caption?: string, title?: string) => void;
}

export function ReportAttachment({ token, file, caption, title, onOpenImage }: ReportAttachmentProps) {
  const [src, setSrc] = useState("");
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let objectUrl = "";
    let cancelled = false;
    setSrc("");
    setFailed(false);
    api
      .fetchMediaObjectUrl(token, file.url)
      .then((url) => {
        objectUrl = url;
        if (cancelled) {
          URL.revokeObjectURL(url);
          return;
        }
        setSrc(url);
      })
      .catch(() => {
        if (!cancelled) setFailed(true);
      });
    return () => {
      cancelled = true;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [token, file.url]);

  if (failed) {
    return <p className="caption-snippet">The attachment could not be loaded.</p>;
  }
  if (!src) {
    return <p className="caption-snippet">Loading attachment…</p>;
  }
  if (file.kind === "audio") {
    return <AudioPlayerWidget src={src} caption={caption} title={title || "Community voice note"} />;
  }
  return (
    <div className="photo-entry">
      <button
        type="button"
        className="photo-thumb-btn"
        onClick={(event) => {
          event.stopPropagation();
          onOpenImage(src, caption, title);
        }}
        title="Open photo"
      >
        <img src={src} alt={caption || "Community report"} className="photo-thumb" />
        <span className="thumb-zoom-overlay">
          <Eye size={12} />
          Zoom
        </span>
      </button>
      {caption ? <p className="caption-snippet">{caption}</p> : null}
    </div>
  );
}
