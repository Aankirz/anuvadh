'use client';

import { useEffect, useRef, useState } from 'react';
import { cn } from '@/lib/utils';

/** Colours (linear-ish sRGB) and motion speed for each agent state. */
export const ORB_STATES = {
  idle: { colors: [[0.22, 0.4, 0.95], [0.42, 0.34, 0.92], [0.3, 0.72, 0.95]], speed: 0.22 },
  listening: { colors: [[0.16, 0.52, 1], [0.2, 0.8, 0.98], [0.5, 0.42, 1]], speed: 0.45 },
  thinking: { colors: [[0.55, 0.3, 1], [0.25, 0.45, 1], [0.92, 0.42, 0.86]], speed: 1.15 },
  ready: { colors: [[0.08, 0.6, 0.9], [0.1, 0.82, 0.72], [0.55, 0.95, 1]], speed: 0.38 },
  alert: { colors: [[0.98, 0.48, 0.2], [0.94, 0.24, 0.34], [1, 0.72, 0.3]], speed: 0.7 },
};

const VERTEX = `attribute vec2 p; void main() { gl_Position = vec4(p, 0.0, 1.0); }`;

// 3D simplex noise: Ashima Arts / Stefan Gustavson (MIT).
const FRAGMENT = `
precision highp float;
uniform vec2 uSize; uniform float uTime; uniform float uLevel;
uniform vec3 uC1; uniform vec3 uC2; uniform vec3 uC3;
vec3 mod289(vec3 x) { return x - floor(x * (1.0 / 289.0)) * 289.0; }
vec4 mod289(vec4 x) { return x - floor(x * (1.0 / 289.0)) * 289.0; }
vec4 permute(vec4 x) { return mod289(((x * 34.0) + 1.0) * x); }
vec4 taylorInvSqrt(vec4 r) { return 1.79284291400159 - 0.85373472095314 * r; }
float snoise(vec3 v) {
  const vec2 C = vec2(1.0 / 6.0, 1.0 / 3.0); const vec4 D = vec4(0.0, 0.5, 1.0, 2.0);
  vec3 i = floor(v + dot(v, C.yyy)); vec3 x0 = v - i + dot(i, C.xxx);
  vec3 g = step(x0.yzx, x0.xyz); vec3 l = 1.0 - g; vec3 i1 = min(g.xyz, l.zxy); vec3 i2 = max(g.xyz, l.zxy);
  vec3 x1 = x0 - i1 + C.xxx; vec3 x2 = x0 - i2 + C.yyy; vec3 x3 = x0 - D.yyy;
  i = mod289(i);
  vec4 p = permute(permute(permute(i.z + vec4(0.0, i1.z, i2.z, 1.0)) + i.y + vec4(0.0, i1.y, i2.y, 1.0)) + i.x + vec4(0.0, i1.x, i2.x, 1.0));
  float n_ = 0.142857142857; vec3 ns = n_ * D.wyz - D.xzx;
  vec4 j = p - 49.0 * floor(p * ns.z * ns.z); vec4 x_ = floor(j * ns.z); vec4 y_ = floor(j - 7.0 * x_);
  vec4 x = x_ * ns.x + ns.yyyy; vec4 y = y_ * ns.x + ns.yyyy; vec4 h = 1.0 - abs(x) - abs(y);
  vec4 b0 = vec4(x.xy, y.xy); vec4 b1 = vec4(x.zw, y.zw);
  vec4 s0 = floor(b0) * 2.0 + 1.0; vec4 s1 = floor(b1) * 2.0 + 1.0; vec4 sh = -step(h, vec4(0.0));
  vec4 a0 = b0.xzyw + s0.xzyw * sh.xxyy; vec4 a1 = b1.xzyw + s1.xzyw * sh.zzww;
  vec3 p0 = vec3(a0.xy, h.x); vec3 p1 = vec3(a0.zw, h.y); vec3 p2 = vec3(a1.xy, h.z); vec3 p3 = vec3(a1.zw, h.w);
  vec4 norm = taylorInvSqrt(vec4(dot(p0, p0), dot(p1, p1), dot(p2, p2), dot(p3, p3)));
  p0 *= norm.x; p1 *= norm.y; p2 *= norm.z; p3 *= norm.w;
  vec4 m = max(0.6 - vec4(dot(x0, x0), dot(x1, x1), dot(x2, x2), dot(x3, x3)), 0.0); m = m * m;
  return 42.0 * dot(m * m, vec4(dot(p0, x0), dot(p1, x1), dot(p2, x2), dot(p3, x3)));
}
void main() {
  vec2 uv = (gl_FragCoord.xy * 2.0 - uSize) / min(uSize.x, uSize.y);
  float r = length(uv);
  vec2 dir = r > 0.0 ? uv / r : vec2(0.0);
  float t = uTime;
  float wobble = snoise(vec3(dir * 1.1, t * 0.5)) * (0.022 + uLevel * 0.05)
               + snoise(vec3(dir * 1.9, t * 0.8 + 4.0)) * (0.005 + uLevel * 0.018);
  float radius = 0.64 * (1.0 + uLevel * 0.07) + wobble;
  float inside = 1.0 - smoothstep(radius - 0.01, radius + 0.004, r);
  float rr = clamp(r / radius, 0.0, 1.0);
  float z = sqrt(max(1.0 - rr * rr, 0.0));
  vec3 n = vec3(uv / radius, z);
  float swirl = snoise(vec3(n.xy * 0.85 + vec2(0.0, t * 0.12), t * 0.3));
  float swirl2 = snoise(vec3(n.yx * 1.25 - t * 0.1, t * 0.42 + 9.0));
  vec3 color = mix(uC1, uC2, smoothstep(-0.7, 0.7, swirl));
  color = mix(color, uC3, smoothstep(0.0, 0.85, swirl2) * 0.7);
  float bands = 0.5 + 0.5 * sin((n.y * 0.8 + n.x * 0.35 + swirl * 0.7) * 7.0 + t * 1.4);
  color += pow(bands, 6.0) * mix(uC3, vec3(1.0), 0.5) * 0.35 * z;
  float fresnel = pow(1.0 - z, 1.8);
  color = color * (0.58 + 0.42 * z) + fresnel * mix(uC3, vec3(1.0), 0.45) * 1.15;
  float spec = pow(max(dot(normalize(n), normalize(vec3(-0.4, 0.55, 0.75))), 0.0), 40.0);
  color += spec * 0.45;
  float core = smoothstep(0.6, 0.0, rr) * (0.14 + uLevel * 0.4);
  color += core * mix(uC2, vec3(1.0), 0.55);
  float glow = exp(-max(r - radius, 0.0) * 5.5) * (0.42 + uLevel * 0.6) * (1.0 - inside) * (1.0 - smoothstep(0.82, 0.99, r));
  vec3 glowColor = mix(uC1, uC3, 0.5);
  float alpha = inside + glow * 0.85;
  vec3 rgb = color * inside + glowColor * glow * 0.85;
  gl_FragColor = vec4(rgb, alpha);
}`;

function compile(gl, type, source) {
  const shader = gl.createShader(type);
  gl.shaderSource(shader, source);
  gl.compileShader(shader);
  return shader;
}

function setupGl(canvas) {
  const gl = canvas.getContext('webgl', { premultipliedAlpha: true, alpha: true, antialias: true });
  if (!gl) return null;
  const program = gl.createProgram();
  gl.attachShader(program, compile(gl, gl.VERTEX_SHADER, VERTEX));
  gl.attachShader(program, compile(gl, gl.FRAGMENT_SHADER, FRAGMENT));
  gl.linkProgram(program);
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) return null;
  gl.useProgram(program);
  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
  const position = gl.getAttribLocation(program, 'p');
  gl.enableVertexAttribArray(position);
  gl.vertexAttribPointer(position, 2, gl.FLOAT, false, 0, 0);
  const uniform = name => gl.getUniformLocation(program, name);
  return { gl, size: uniform('uSize'), time: uniform('uTime'), level: uniform('uLevel'), colors: ['uC1', 'uC2', 'uC3'].map(uniform) };
}

/** Loudness (0..1) of the given streams, measured without re-rendering React. */
function useAudioLevel(streams) {
  const level = useRef(0);
  const latest = useRef(streams);
  latest.current = streams;
  // A new array each render is fine: the meter only restarts when the set of streams changes.
  const key = streams.filter(Boolean).map(stream => stream.id).join(',');
  useEffect(() => {
    const live = latest.current.filter(Boolean);
    if (!live.length) return;
    const context = new AudioContext();
    const analysers = live.map(stream => {
      const analyser = context.createAnalyser();
      analyser.fftSize = 512;
      context.createMediaStreamSource(stream).connect(analyser);
      return analyser;
    });
    const buffer = new Float32Array(512);
    let frame;
    const read = () => {
      let peak = 0;
      for (const analyser of analysers) {
        analyser.getFloatTimeDomainData(buffer);
        let sum = 0;
        for (const sample of buffer) sum += sample * sample;
        peak = Math.max(peak, Math.sqrt(sum / buffer.length));
      }
      level.current = Math.min(1, peak * 6);
      frame = requestAnimationFrame(read);
    };
    read();
    return () => {
      cancelAnimationFrame(frame);
      level.current = 0;
      void context.close().catch(() => {});
    };
  }, [key]);
  return level;
}

/**
 * The agent's face: a liquid sphere whose colour and pace show what the agent is doing,
 * and which swells with the call audio. Still image when the user prefers reduced motion.
 * @param {{ state: keyof typeof ORB_STATES, streams?: (MediaStream | null)[], className?: string }} props
 */
export function AgentOrb({ state = 'idle', streams = [], className }) {
  const canvas = useRef(null);
  const target = useRef(ORB_STATES.idle);
  const level = useAudioLevel(streams);
  const [still] = useState(() => typeof window !== 'undefined' && matchMedia('(prefers-reduced-motion: reduce)').matches);
  target.current = ORB_STATES[state] ?? ORB_STATES.idle;

  useEffect(() => {
    const element = canvas.current;
    const setup = element && setupGl(element);
    if (!setup) return;
    const { gl } = setup;
    const colors = target.current.colors.map(color => [...color]);
    let speed = target.current.speed;
    let time = 2;
    let smoothLevel = 0;
    let last = performance.now();
    let frame;

    const resize = () => {
      const ratio = Math.min(devicePixelRatio || 1, 2);
      element.width = Math.round(element.clientWidth * ratio);
      element.height = Math.round(element.clientHeight * ratio);
      gl.viewport(0, 0, element.width, element.height);
    };
    const observer = new ResizeObserver(resize);
    observer.observe(element);
    resize();

    const draw = now => {
      const delta = Math.min((now - last) / 1000, 0.05);
      last = now;
      const ease = 1 - Math.exp(-delta * 3);
      colors.forEach((color, i) => color.forEach((value, c) => { color[c] = value + (target.current.colors[i][c] - value) * ease; }));
      speed += (target.current.speed - speed) * ease;
      smoothLevel += (level.current - smoothLevel) * (1 - Math.exp(-delta * 12));
      time += delta * (speed + smoothLevel * 0.8);
      gl.uniform2f(setup.size, element.width, element.height);
      gl.uniform1f(setup.time, time);
      gl.uniform1f(setup.level, smoothLevel);
      setup.colors.forEach((location, i) => gl.uniform3fv(location, colors[i]));
      gl.clearColor(0, 0, 0, 0);
      gl.clear(gl.COLOR_BUFFER_BIT);
      gl.drawArrays(gl.TRIANGLES, 0, 3);
      if (!still) frame = requestAnimationFrame(draw);
    };
    frame = requestAnimationFrame(draw);
    return () => {
      cancelAnimationFrame(frame);
      observer.disconnect();
      gl.getExtension('WEBGL_lose_context')?.loseContext();
    };
    // A still orb redraws once per state change; a moving one follows the target colours itself.
  }, [level, still, still ? state : null]);

  return <canvas ref={canvas} aria-hidden="true" className={cn('block aspect-square', className)} />;
}
