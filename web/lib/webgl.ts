/** A fragment shader drawn over a whole canvas. */
export interface Painter {
  draw: (uniforms: Record<string, number | [number, number]>) => void;
  dispose: () => void;
}

const VERTEX = "attribute vec2 p;void main(){gl_Position=vec4(p,0.,1.);}";

/** Compile `fragment` for `canvas`. Returns null where WebGL is missing, so callers keep their CSS fallback. */
export function createPainter(canvas: HTMLCanvasElement, fragment: string): Painter | null {
  const gl = canvas.getContext("webgl", { antialias: false, premultipliedAlpha: true, powerPreference: "low-power" });
  if (!gl) return null;
  const program = gl.createProgram();
  for (const [type, source] of [
    [gl.VERTEX_SHADER, VERTEX],
    [gl.FRAGMENT_SHADER, fragment],
  ] as const) {
    const shader = gl.createShader(type);
    if (!shader) return null;
    gl.shaderSource(shader, source);
    gl.compileShader(shader);
    gl.attachShader(program, shader);
  }
  gl.linkProgram(program);
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) return null;
  gl.useProgram(program);

  const buffer = gl.createBuffer();
  gl.bindBuffer(gl.ARRAY_BUFFER, buffer);
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
  const corner = gl.getAttribLocation(program, "p");
  gl.enableVertexAttribArray(corner);
  gl.vertexAttribPointer(corner, 2, gl.FLOAT, false, 0, 0);

  const locations = new Map<string, WebGLUniformLocation | null>();
  return {
    draw(uniforms) {
      gl.viewport(0, 0, canvas.width, canvas.height);
      for (const [name, value] of Object.entries(uniforms)) {
        if (!locations.has(name)) locations.set(name, gl.getUniformLocation(program, name));
        const location = locations.get(name) ?? null;
        if (typeof value === "number") gl.uniform1f(location, value);
        else gl.uniform2f(location, value[0], value[1]);
      }
      gl.drawArrays(gl.TRIANGLES, 0, 3);
    },
    dispose() {
      gl.deleteBuffer(buffer);
      gl.deleteProgram(program);
    },
  };
}

/** Call `frame` on every animation frame while `element` is on screen, or once when less motion is asked for. */
export function whileVisible(element: Element, frame: (seconds: number) => void): () => void {
  const still = matchMedia("(prefers-reduced-motion: reduce)");
  let raf = 0;
  const tick = (ms: number) => {
    frame(still.matches ? 4 : ms / 1000);
    raf = still.matches ? 0 : requestAnimationFrame(tick);
  };
  const observer = new IntersectionObserver(([entry]) => {
    cancelAnimationFrame(raf);
    raf = entry.isIntersecting ? requestAnimationFrame(tick) : 0;
  });
  observer.observe(element);
  return () => {
    observer.disconnect();
    cancelAnimationFrame(raf);
  };
}
