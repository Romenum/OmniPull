import React from 'react';
import {
  Camera,
  Globe,
  Image as ImageIcon,
  MessageCircle,
  Play,
  Send,
  Sparkles,
  Video,
} from 'lucide-react';

export function PlatformIconGlyph({
  platformId,
  className = 'w-4 h-4',
}: {
  platformId: string;
  className?: string;
}) {
  switch (platformId) {
    case 'tiktok':
      return (
        <svg viewBox="0 0 24 24" fill="currentColor" className={className} aria-hidden="true">
          <path d="M19.59 6.69a4.83 4.83 0 0 1-3.77-4.25V2h-3.45v13.67a2.89 2.89 0 0 1-2.88 2.5 2.89 2.89 0 0 1-2.89-2.89 2.89 2.89 0 0 1 2.89-2.89c.28 0 .54.04.79.1v-3.5a6.37 6.37 0 0 0-.79-.05A6.34 6.34 0 0 0 3.15 15.2a6.34 6.34 0 0 0 6.34 6.34 6.34 6.34 0 0 0 6.34-6.34V8.73a8.19 8.19 0 0 0 4.76 1.52v-3.4a4.85 4.85 0 0 1-1-.16Z" />
        </svg>
      );
    case 'instagram':
      return (
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" className={className}>
          <rect x="2" y="2" width="20" height="20" rx="5" />
          <circle cx="12" cy="12" r="4" />
          <circle cx="17.5" cy="6.5" r="1" fill="currentColor" stroke="none" />
        </svg>
      );
    case 'twitter':
      return (
        <svg viewBox="0 0 24 24" fill="currentColor" className={className}>
          <path d="M18.244 2.25h3.308l-7.227 8.26 8.502 11.24H16.17l-5.214-6.817L4.99 21.75H1.68l7.73-8.835L1.254 2.25H8.08l4.713 6.231zm-1.161 17.52h1.833L7.084 4.126H5.117z" />
        </svg>
      );
    case 'facebook':
      return (
        <svg viewBox="0 0 24 24" fill="currentColor" className={className}>
          <path d="M14 13.5h2.5l1-4H14v-2c0-1.03 0-2 2-2h1.5V2.14c-.326-.043-1.557-.14-2.857-.14C11.928 2 10 3.657 10 6.7v2.8H7v4h3V22h4v-8.5z" />
        </svg>
      );
    case 'youtube':
    case 'vimeo':
    case 'dailymotion':
    case 'streamable':
      return <Play className={className} />;
    case 'telegram':
      return <Send className={className} />;
    case 'reddit':
    case 'threads':
    case 'bluesky':
    case 'mastodon':
      return <MessageCircle className={className} />;
    case 'pinterest':
    case 'vsco':
    case 'flickr':
    case '500px':
    case 'behance':
    case 'deviantart':
    case 'artstation':
      return <Camera className={className} />;
    case 'imgur':
    case 'tumblr':
      return <ImageIcon className={className} />;
    case 'vk':
    case 'kwai':
    case 'twitch':
      return <Video className={className} />;
    case 'webpage':
      return <Globe className={className} />;
    default:
      return <Sparkles className={className} />;
  }
}
