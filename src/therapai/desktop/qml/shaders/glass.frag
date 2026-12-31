#version 440
// A frosted sheet: the blurred valley behind this exact spot, darkened so text stays readable.
layout(location = 0) in vec2 qt_TexCoord0;
layout(location = 0) out vec4 fragColor;
layout(std140, binding = 0) uniform buf {
    mat4 qt_Matrix;
    float qt_Opacity;
    vec2 size;
    vec2 windowSize;
    float radius;
    float tintAmount;
    vec4 tint;
};
layout(binding = 1) uniform sampler2D frost;

float box(vec2 p, vec2 half_size, float r) {
    vec2 q = abs(p) - half_size + r;
    return min(max(q.x, q.y), 0.0) + length(max(q, 0.0)) - r;
}

float grain(vec2 p) {
    return fract(sin(dot(p, vec2(12.9898, 78.233))) * 43758.5453);
}

void main() {
    vec2 p = (qt_TexCoord0 - 0.5) * size;
    float d = box(p, size * 0.5, radius);
    float inside = clamp(0.5 - d, 0.0, 1.0);

    vec3 behind = texture(frost, clamp(gl_FragCoord.xy / windowSize, 0.0, 1.0)).rgb;
    // Even out the brightness so a panel in front of the sunset is as readable as any other.
    float bright = dot(behind, vec3(0.2126, 0.7152, 0.0722));
    behind *= min(1.0, 0.34 / max(bright, 0.001));
    vec3 color = mix(behind, tint.rgb, tintAmount);
    color += 0.035 * (1.0 - smoothstep(0.0, 0.5, qt_TexCoord0.y));
    color += (grain(gl_FragCoord.xy) - 0.5) * 0.012;

    // Light catches the upper edge and fades away below.
    float rim = smoothstep(-1.6, -0.4, d);
    float fall = mix(0.34, 0.07, smoothstep(0.0, 0.85, qt_TexCoord0.y));
    color = mix(color, vec3(1.0, 0.95, 0.88), rim * fall);
    fragColor = vec4(color, 1.0) * inside * qt_Opacity;
}
