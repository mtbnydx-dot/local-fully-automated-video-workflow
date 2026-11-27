import { useState } from 'react'
import { ZoomIn } from 'lucide-react'
import type { MediaRef } from '../types'
import { Dialog } from './Dialog'

export function MediaGallery({ images }: { images: MediaRef[] }) {
  const [selected, setSelected] = useState<MediaRef | null>(null)
  return (
    <>
      <div className="ref-list">
        {images.map((media, index) => (
          <button key={media.path} className="ref-item" onClick={() => setSelected(media)} title={media.label}>
            <img src={media.url} loading="lazy" alt={media.label} />
            <span>
              {index + 1} · {media.label}
            </span>
          </button>
        ))}
      </div>
      {selected && <ImageLightbox image={selected} close={() => setSelected(null)} />}
    </>
  )
}

export function ImageLightbox({ image, close }: { image: MediaRef; close: () => void }) {
  return (
    <Dialog title={image.label} onClose={close} className="lightbox">
      <img src={image.url} alt={image.label} />
      <div className="lightbox-path">{image.path}</div>
    </Dialog>
  )
}

export function ImagePreview({ image }: { image: MediaRef }) {
  const [zoom, setZoom] = useState(false)
  return (
    <>
      <button className="image-preview" onClick={() => setZoom(true)} aria-label={'放大 ' + image.label}>
        <img src={image.url} alt={image.label} />
        <span>
          <ZoomIn size={15} /> 查看大图
        </span>
      </button>
      {zoom && <ImageLightbox image={image} close={() => setZoom(false)} />}
    </>
  )
}
