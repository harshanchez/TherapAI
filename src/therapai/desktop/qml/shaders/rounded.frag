#version 440
// Rounds the corners of the camera picture and darkens its lower edge a little behind the controls.
layout(location = 0) in vec2 qt_TexCoord0;
layout(location = 0) out vec4 fragColor;
layout(std140, binding = 0) uniform buf {
    mat4 qt_Matrix;
    float qt_Opacity;
    vec2 size;
    float radius;
};
layout(binding = 1) uniform sampler2D source;

void main() {
    vec2 q = abs((qt_TexCoord0 - 0.5) * size) - size * 0.5 + radius;
    float d = min(max(q.x, q.y), 0.0) + length(max(q, 0.0)) - radius;
    vec4 color = texture(source, qt_TexCoord0);
    color.rgb *= 1.0 - 0.32 * smoothstep(0.62, 1.0, qt_TexCoord0.y);
    fragColor = color * clamp(0.5 - d, 0.0, 1.0) * qt_Opacity;
}
