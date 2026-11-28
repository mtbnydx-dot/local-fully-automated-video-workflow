import { useState } from 'react'
import { ZoomIn } from 'lucide-react'
import type { MediaRef } from '../types'
import { Dialog } from './Dialog'
import PathCopy from './PathCopy'

export function MediaGallery({ images }: { images: MediaRef[] }) {
  const [selected, setSelected] = useState<MediaRef | null>(null)
  return <>
    <div className="ref-list">{images.map((m, index) => <div key={m.path} className="ref-with-path" title={m.relPath}>
      <button type="button" className="ref-item" onClick={() => setSelected(m)} disabled={!m.url}>
        {m.url && <img src={m.thumbUrl ?? m.url} loading="lazy" alt={m.label} />}<span>{index + 1} · {m.label}</span>
      </button><PathCopy path={m.relPath} />
    </div>)}</div>
    {selected && <ImageLightbox image={selected} close={() => setSelected(null)} />}
  </>
}

export function ImageLightbox({ image, close }: { image: MediaRef; close: () => void }) {
  return <Dialog title={image.label} onClose={close} className="lightbox">
    <img src={image.originalUrl || image.url} alt={image.label} title={image.originalRelPath ?? image.relPath} />
    <div className="lightbox-path"><PathCopy path={image.originalRelPath ?? image.relPath ?? image.path} show />
      <a href={image.originalUrl || image.url} target="_blank" rel="noreferrer">查看原图 ↗</a></div>
  </Dialog>
}

export function ImagePreview({ image }: { image: MediaRef }) {
  const [zoom, setZoom] = useState(false)
  return <>
    <button type="button" className="image-preview" title={image.relPath} onClick={() => setZoom(true)} aria-label={'放大 ' + image.label}>
      <img src={image.thumbUrl ?? image.url} alt={image.label} loading="lazy" /><span><ZoomIn size={15} /> 查看原图</span>
    </button><PathCopy path={image.relPath} show />
    {zoom && <ImageLightbox image={image} close={() => setZoom(false)} />}
  </>
}
