import { useEffect, useState } from 'react'
import { apiDownloadBlob } from '@/api/client'

interface AuthImageProps {
  path: string
  alt: string
  className?: string
}

export function AuthImage({ path, alt, className }: AuthImageProps) {
  const [objectUrl, setObjectUrl] = useState<string | null>(null)
  const [failed, setFailed] = useState(false)

  useEffect(() => {
    let active = true
    let createdUrl: string | null = null
    setFailed(false)
    setObjectUrl(null)

    apiDownloadBlob(path)
      .then((blob) => {
        if (!active) return
        createdUrl = URL.createObjectURL(blob)
        setObjectUrl(createdUrl)
      })
      .catch(() => {
        if (active) setFailed(true)
      })

    return () => {
      active = false
      if (createdUrl) {
        URL.revokeObjectURL(createdUrl)
      }
    }
  }, [path])

  if (failed) {
    return (
      <div className="w-full h-full flex items-center justify-center text-body-sm text-text-secondary p-gutter-sm">
        Protected image unavailable
      </div>
    )
  }

  if (!objectUrl) {
    return (
      <div className="w-full h-full flex items-center justify-center text-body-sm text-text-secondary p-gutter-sm">
        Loading authenticated image...
      </div>
    )
  }

  return <img src={objectUrl} alt={alt} className={className} />
}
