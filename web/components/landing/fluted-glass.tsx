"use client";

// Relay's colours seen through ribbed glass. Drawn live, with a plain gradient where WebGL is missing.
import { useEffect, useRef } from "react";

import { cn } from "@/lib/format";
import { createPainter, whileVisible } from "@/lib/webgl";

const FRAGMENT = `
precision highp float;
uniform vec2 size;
uniform float time, rib, level, swell;

vec3 ramp(float d) {
  vec3 c = mix(vec3(.027,.055,.043), vec3(.043,.353,.263), smoothstep(-.42, -.12, d));
  c = mix(c, vec3(.784,.945,.412), smoothstep(-.12, .06, d));
  c = mix(c, vec3(.945,.965,.925), smoothstep(.06, .3, d));
  return c;
}

void main() {
  vec2 uv = gl_FragCoord.xy / size;
  float aspect = size.x / size.y;
  float ribs = size.x / rib;
  float f = fract(uv.x * ribs);
  // Each rib is a small lens: it shows a wider slice of what is behind it.
  float x = (floor(uv.x * ribs) + .5 + (f - .5) * 3.6) / ribs * max(aspect, .8);
  float t = time * .22;
  float wave = level + swell * (.20 * sin(x * 2.1 + t) + .09 * sin(x * 4.7 - t * 1.3) + .05 * sin(x * 9. + t * .7));
  vec3 c = ramp((uv.y - wave) * (.85 + .15 * sin(x * 3. - t)));
  c *= 1. - .30 * pow(f, 5.) - .10 * pow(1. - f, 8.);
  c += .05 * smoothstep(.12, .3, f) * (1. - smoothstep(.3, .55, f));
  c += (fract(sin(dot(gl_FragCoord.xy, vec2(12.9898, 78.233))) * 43758.5453) - .5) * .028;
  gl_FragColor = vec4(c, 1.);
}`;

/** `level` is how high the dark part reaches, from 0 (none) to 1 (all); `swell` is how far it moves from there. */
export function FlutedGlass({ level = 0.5, swell = 1, className }: { level?: number; swell?: number; className?: string }) {
  const ref = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    const canvas = ref.current;
    const painter = canvas && createPainter(canvas, FRAGMENT);
    if (!canvas || !painter) return;
    const stop = whileVisible(canvas, (time) => {
      const ratio = Math.min(devicePixelRatio, 1.5);
      const width = Math.round(canvas.clientWidth * ratio);
      const height = Math.round(canvas.clientHeight * ratio);
      if (canvas.width !== width || canvas.height !== height) {
        canvas.width = width;
        canvas.height = height;
      }
      painter.draw({ size: [width, height], time, rib: 34 * ratio, level, swell });
    });
    return () => {
      stop();
      painter.dispose();
    };
  }, [level, swell]);

  return (
    <canvas
      ref={ref}
      aria-hidden
      className={cn(
        "absolute inset-0 size-full bg-[linear-gradient(#f1f6ec,#c8f169_35%,#0b5a43_60%,#070e0b)]",
        className,
      )}
    />
  );
}
