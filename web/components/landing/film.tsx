"use client";

// The product film. It plays silently while it is on screen, and starts again with sound when asked.
import { Volume2 } from "lucide-react";
import { useEffect, useRef, useState } from "react";

export function Film() {
  const ref = useRef<HTMLVideoElement>(null);
  const [sound, setSound] = useState(false);

  useEffect(() => {
    const video = ref.current;
    if (!video || sound || matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const watcher = new IntersectionObserver(
      ([entry]) => {
        // A browser may refuse to autoplay; the still picture stays and the button still works.
        if (entry.isIntersecting) video.play().catch(() => undefined);
        else video.pause();
      },
      { threshold: 0.35 },
    );
    watcher.observe(video);
    return () => watcher.disconnect();
  }, [sound]);

  const playWithSound = () => {
    const video = ref.current;
    if (!video) return;
    video.muted = false;
    video.currentTime = 0;
    video.focus();
    video.play().catch(() => undefined);
    setSound(true);
  };

  return (
    <figure>
      <div className="relative overflow-hidden rounded-[10px] ring-1 ring-white/15">
        <video
          ref={ref}
          src="/landing/film.mp4"
          poster="/landing/film.webp"
          width={1600}
          height={900}
          muted={!sound}
          loop={!sound}
          controls={sound}
          playsInline
          preload="metadata"
          tabIndex={-1}
          aria-label="The Relay film"
          className="block aspect-video w-full bg-[#050a09]"
        />
        {!sound && (
          <button
            type="button"
            onClick={playWithSound}
            className="absolute right-3 bottom-3 inline-flex min-h-11 items-center gap-2 rounded-md bg-white px-4 text-[15px] font-semibold text-[#0b0c0b] transition-colors hover:bg-turn focus-visible:outline-turn sm:right-5 sm:bottom-5"
          >
            <Volume2 aria-hidden className="size-4" />
            Play with sound
          </button>
        )}
      </div>
      <figcaption className="mt-4 flex flex-wrap justify-between gap-x-8 gap-y-1 text-sm text-white/60">
        <span>Relay in 53 seconds</span>
        <span>Voice and music made with ElevenLabs</span>
      </figcaption>
    </figure>
  );
}
