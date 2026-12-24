"use client";

// The five agents as solid shapes, drawn as black and white dots. Scrolling turns one into the next.
import { useEffect, useRef, type RefObject } from "react";

import { createPainter, whileVisible } from "@/lib/webgl";

/** Screen pixels per dot. */
const DOT = 3;

const FRAGMENT = `
precision highp float;
uniform vec2 size;
uniform float time, from, to, blend;

mat2 turn(float a) { float c = cos(a), s = sin(a); return mat2(c, -s, s, c); }
float box(vec3 p, vec3 b) { vec3 q = abs(p) - b; return length(max(q, 0.)) + min(max(q.x, max(q.y, q.z)), 0.); }
float ring(vec3 p, float r, float w, float h) {
  vec2 q = abs(vec2(length(p.xz) - r, p.y)) - vec2(w, h);
  return length(max(q, 0.)) + min(max(q.x, q.y), 0.);
}

// Folio: a stack of pages, each turned a little further than the one below.
float folio(vec3 p) {
  float d = 9.;
  for (int i = 0; i < 7; i++) {
    float k = float(i) - 3.;
    vec3 q = p - vec3(0., k * .29, 0.);
    q.xz = turn(k * (.2 + .07 * sin(time * .7)) - .5) * q.xz;
    d = min(d, box(q, vec3(.72, .035, .98)));
  }
  return d * .9;
}
// Gauge: rings turning inside each other around a fixed needle.
float gauge(vec3 p) {
  vec3 q = p;
  q.yz = turn(1.15) * q.yz;
  float d = ring(q, 1.18, .05, .13);
  q.xy = turn(time * .45) * q.xy;
  d = min(d, ring(q, .88, .05, .12));
  q.yz = turn(time * .6 + 1.) * q.yz;
  d = min(d, ring(q, .58, .05, .11));
  return min(d, length(p) - .24);
}
// Quill: one flat stroke, twisted.
float quill(vec3 p) {
  p.xy = turn(.32) * p.xy;
  float w = .62 * (1. - .55 * smoothstep(-.2, 1.35, abs(p.y)));
  p.xz = turn(p.y * 1.9 + time * .35) * p.xz;
  return box(p, vec3(w, 1.32, .045)) * .55;
}
// Dispatch: parcels moving apart and back together.
float dispatch(vec3 p) {
  float gap = .60 + .07 * sin(time * .9);
  vec3 q = p - gap * clamp(floor(p / gap + .5), -1., 1.);
  return box(q, vec3(.225)) - .015;
}
// Tempo: a ball cut in slices that swing like a metronome.
float tempo(vec3 p) {
  p.x -= .16 * sin(time * 1.4 + p.y * 2.2);
  float slice = abs(fract(p.y * 4.5) - .5) / 4.5 - .062;
  return max(length(p) - 1.2, slice) * .8;
}
float shape(float id, vec3 p) {
  if (id < .5) return folio(p);
  if (id < 1.5) return gauge(p);
  if (id < 2.5) return quill(p);
  if (id < 3.5) return dispatch(p);
  return tempo(p);
}
float scene(vec3 p) {
  float d = shape(from, p);
  if (blend > .001) {
    d = mix(d, shape(to, p), blend);
    d += sin(p.x * 8. + time) * sin(p.y * 8.) * sin(p.z * 8.) * .34 * blend * (1. - blend);
  }
  return d;
}

float b2(vec2 a) { a = floor(a); return fract(a.x / 2. + a.y * a.y * .75); }
float b4(vec2 a) { return b2(.5 * a) * .25 + b2(a); }
float bayer(vec2 a) { return b4(.5 * a) * .25 + b2(a); }

void main() {
  vec2 uv = (gl_FragCoord.xy * 2. - size) / min(size.x, size.y) * 1.34;
  mat2 yaw = turn(.55 * sin(time * .35) + .5), pitch = turn(.42);
  vec3 ro = vec3(0., 0., 5.2), rd = normalize(vec3(uv, -3.1));
  ro.yz = pitch * ro.yz; rd.yz = pitch * rd.yz;
  ro.xz = yaw * ro.xz; rd.xz = yaw * rd.xz;

  float t = 3., d;
  bool hit = false;
  for (int i = 0; i < 64; i++) {
    d = scene(ro + rd * t);
    if (d < .004) { hit = true; break; }
    t += d * .85;
    if (t > 7.5) break;
  }

  float light = 0., shine = 0.;
  if (hit) {
    vec3 p = ro + rd * t;
    vec2 e = vec2(.006, -.006);
    vec3 n = normalize(e.xyy * scene(p + e.xyy) + e.yyx * scene(p + e.yyx) + e.yxy * scene(p + e.yxy) + e.xxx * scene(p + e.xxx));
    vec3 l = vec3(-.55, .7, .6);
    l.yz = pitch * l.yz; l.xz = yaw * l.xz;
    l = normalize(l);
    float facing = max(dot(n, l), 0.);
    light = .07 + .85 * pow(facing, 1.35) + .22 * pow(1. - max(dot(n, -rd), 0.), 3.);
    // A highlight on Quill's flat faces would look like eyes, so it has none.
    shine = pow(max(dot(reflect(rd, n), l), 0.), 14.) * step(.5, abs(from + step(.5, blend) - 2.));
  } else {
    light = .075 * smoothstep(1.35, .5, length(uv));
  }
  float on = step(bayer(gl_FragCoord.xy) + .02, light);
  vec3 ink = mix(vec3(.95, .953, .945), vec3(.784, .945, .412), step(.45, shine));
  gl_FragColor = vec4(ink * on, on);
}`;

/** `position` runs from 0 (the first agent) to 4 (the last); the numbers between are the change from one to the next. */
export function AgentShape({ position, className }: { position: RefObject<number>; className?: string }) {
  const ref = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    const canvas = ref.current;
    const parent = canvas?.parentElement;
    const painter = canvas && createPainter(canvas, FRAGMENT);
    if (!canvas || !parent || !painter) return;

    const paint = (time: number) => {
      const width = Math.floor(parent.clientWidth / DOT);
      const height = Math.floor(parent.clientHeight / DOT);
      if (canvas.width !== width || canvas.height !== height) {
        canvas.width = width;
        canvas.height = height;
        canvas.style.width = `${width * DOT}px`;
        canvas.style.height = `${height * DOT}px`;
      }
      const from = Math.min(Math.floor(position.current), 4);
      painter.draw({ size: [width, height], time, from, to: Math.min(from + 1, 4), blend: position.current - from });
    };

    const stop = whileVisible(canvas, paint);
    // With less motion the shape holds still, and only scrolling redraws it.
    const still = matchMedia("(prefers-reduced-motion: reduce)");
    const onScroll = () => still.matches && requestAnimationFrame(() => paint(4));
    addEventListener("scroll", onScroll, { passive: true });
    return () => {
      stop();
      removeEventListener("scroll", onScroll);
      painter.dispose();
    };
  }, [position]);

  return (
    <div aria-hidden className={className}>
      <canvas ref={ref} style={{ imageRendering: "pixelated" }} />
    </div>
  );
}
