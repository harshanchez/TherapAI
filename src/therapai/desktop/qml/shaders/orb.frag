#version 440
// The talk button: a glass sphere with light moving inside it. level makes it swell with a voice.
layout(location = 0) in vec2 qt_TexCoord0;
layout(location = 0) out vec4 fragColor;
layout(std140, binding = 0) uniform buf {
    mat4 qt_Matrix;
    float qt_Opacity;
    float time;
    float level;
    float warmth;
    float energy;
    float pixels;
};

float hash(vec2 p) { return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }

float noise(vec2 p) {
    vec2 i = floor(p), f = fract(p);
    vec2 u = f * f * f * (f * (f * 6.0 - 15.0) + 10.0);
    return mix(mix(hash(i), hash(i + vec2(1, 0)), u.x),
               mix(hash(i + vec2(0, 1)), hash(i + vec2(1, 1)), u.x), u.y);
}

float flow(vec2 p) {
    float sum = 0.0, size = 0.66;
    for (int i = 0; i < 2; ++i) {
        sum += size * noise(p);
        p = mat2(1.6, 1.2, -1.2, 1.6) * p + 3.1;
        size *= 0.5;
    }
    return sum;
}

void main() {
    vec2 p = (qt_TexCoord0 - 0.5) * 2.0;
    float angle = atan(p.y, p.x);
    float far = length(p);
    vec2 around = vec2(cos(angle), sin(angle));
    float ripple = noise(around * 1.25 + time * 0.9) - 0.5;
    float radius = 0.60 + 0.035 * level + ripple * (0.02 * energy + 0.07 * level);

    vec3 deep = vec3(0.05, 0.27, 0.31);
    vec3 aqua = vec3(0.42, 0.80, 0.76);
    vec3 peach = vec3(1.00, 0.69, 0.48);
    vec3 cream = vec3(1.00, 0.955, 0.89);
    vec3 glowColor = mix(aqua, peach, warmth);

    vec2 q = p / radius;
    float rr = dot(q, q);
    float z = sqrt(max(0.0, 1.0 - rr));
    vec2 bent = q * (1.35 - 0.55 * z);
    vec2 drift = vec2(noise(bent * 0.9 + time * 0.22), noise(bent * 0.9 - time * 0.19 + 5.2));
    float a = flow(bent * 0.8 + drift * 1.7 + vec2(time * 0.12, 0.0));
    float b = flow(bent * 0.9 - drift * 1.5 + vec2(0.0, time * 0.15) + 9.0);

    vec3 color = mix(aqua, peach, smoothstep(0.22, 0.78, a + (warmth - 0.5) * 0.5));
    color = mix(color, deep, smoothstep(0.40, 0.95, b) * 0.55 * smoothstep(0.15, 1.0, rr));
    // The middle stays pale so the label is always easy to read.
    color = mix(color, cream, (1.0 - smoothstep(0.05, 0.95, rr)) * 0.86 + 0.06);

    vec3 normal = vec3(q, z);
    float lamp = clamp(dot(normal, normalize(vec3(-0.35, -0.75, 0.55))), 0.0, 1.0);
    color *= 0.70 + 0.38 * lamp;
    float edge = pow(1.0 - z, 3.0);
    color += edge * 0.42 * mix(cream, glowColor, 0.45);
    color += pow(clamp(dot(normal, normalize(vec3(-0.42, -0.62, 0.66))), 0.0, 1.0), 60.0) * 0.55;

    float soft = 2.0 / pixels;
    float inside = 1.0 - smoothstep(radius - soft, radius + soft, far);
    float out_from_edge = max(0.0, far - radius);
    float strength = 0.20 + 0.20 * energy + 0.38 * level;
    float halo = strength * exp(-out_from_edge * (9.0 - 3.5 * level)) * (1.0 - smoothstep(0.80, 1.0, far));

    vec4 sphere = vec4(clamp(color, 0.0, 1.0), 1.0) * inside;
    vec4 glow = vec4(glowColor * halo, halo * 0.35) * (1.0 - inside);
    fragColor = (sphere + glow) * qt_Opacity;
}
