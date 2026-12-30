/*
 * The window and OpenGL layer of redfacet's viewer. It only moves bytes to the GPU and reports
 * input; cameras, scenes and colours are decided in Blood.
 */
/* OpenGL 3.3 functions are looked up at run time, the same way on Linux, macOS and Windows. */
#define GLAD_GL_IMPLEMENTATION
#include "vendor/glad/gl.h"
#define GLFW_INCLUDE_NONE
#include <GLFW/glfw3.h>
#include <stddef.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

#define MAX_EVENTS 256

enum { EVENT_NONE = 0, EVENT_DRAG = 1, EVENT_SCROLL = 2, EVENT_KEY = 3, EVENT_REDRAW = 4 };

struct mesh {
    GLuint vao, vbo, ibo;
    GLenum mode;
    GLsizei count;
    int indexed;
};

struct event {
    int kind;
    double a, b, c;
};

static GLFWwindow *window;
static GLuint program, backdrop, empty_vao;
static GLint u_mvp, u_normal, u_point_size, u_lit, u_points, u_flat, u_override, u_top, u_bottom;
static struct mesh *meshes;
static size_t mesh_count, mesh_capacity;
static struct event events[MAX_EVENTS];
static int event_head, event_tail;
static double last_x, last_y;
static GLuint fbo, fbo_color, fbo_depth, resolve_fbo, resolve_color;
static int fbo_width, fbo_height, target_width, target_height, offscreen;

static const char *VERTEX =
    "#version 330 core\n"
    "layout(location=0) in vec3 position;\n"
    "layout(location=1) in vec3 normal;\n"
    "layout(location=2) in vec3 color;\n"
    "uniform mat4 mvp; uniform mat3 normal_matrix; uniform float point_size;\n"
    "out vec3 v_normal; out vec3 v_color;\n"
    "void main() {\n"
    "  gl_Position = mvp * vec4(position, 1.0);\n"
    "  gl_PointSize = point_size;\n"
    "  v_normal = normal_matrix * normal;\n"
    "  v_color = color;\n"
    "}\n";

static const char *FRAGMENT =
    "#version 330 core\n"
    "in vec3 v_normal; in vec3 v_color;\n"
    "uniform int lit; uniform int points; uniform int flat_color; uniform vec3 override_color;\n"
    "out vec4 result;\n"
    "void main() {\n"
    "  if (points == 1 && length(gl_PointCoord - vec2(0.5)) > 0.5) discard;\n"
    "  vec3 base = flat_color == 1 ? override_color : v_color;\n"
    "  if (lit == 1 && dot(v_normal, v_normal) > 1e-12) {\n"
    "    vec3 n = normalize(v_normal);\n"
    "    float key = abs(dot(n, normalize(vec3(0.35, 0.55, 0.75))));\n"
    "    float fill = abs(dot(n, normalize(vec3(-0.7, -0.2, 0.45))));\n"
    "    base = base * (0.20 + 0.68 * key + 0.20 * fill) + vec3(0.26 * pow(key, 32.0));\n"
    "  }\n"
    "  result = vec4(base, 1.0);\n"
    "}\n";

static const char *BACKDROP_VERTEX =
    "#version 330 core\n"
    "out float height;\n"
    "void main() {\n"
    "  vec2 p = vec2(float((gl_VertexID << 1) & 2), float(gl_VertexID & 2));\n"
    "  height = p.y;\n"
    "  gl_Position = vec4(p * 2.0 - 1.0, 0.0, 1.0);\n"
    "}\n";

static const char *BACKDROP_FRAGMENT =
    "#version 330 core\n"
    "in float height; uniform vec3 top; uniform vec3 bottom; out vec4 result;\n"
    "void main() { result = vec4(mix(bottom, top, clamp(height, 0.0, 1.0)), 1.0); }\n";

static void push_event(int kind, double a, double b, double c) {
    int next = (event_tail + 1) % MAX_EVENTS;
    if (next == event_head) return;
    events[event_tail].kind = kind;
    events[event_tail].a = a;
    events[event_tail].b = b;
    events[event_tail].c = c;
    event_tail = next;
}

/* a: horizontal and b: vertical movement, as fractions of the window height; c: 0 rotate, 1 pan */
static void on_cursor(GLFWwindow *w, double x, double y) {
    int width, height;
    double dx = x - last_x, dy = y - last_y;
    last_x = x;
    last_y = y;
    int left = glfwGetMouseButton(w, GLFW_MOUSE_BUTTON_LEFT) == GLFW_PRESS;
    int middle = glfwGetMouseButton(w, GLFW_MOUSE_BUTTON_MIDDLE) == GLFW_PRESS;
    int right = glfwGetMouseButton(w, GLFW_MOUSE_BUTTON_RIGHT) == GLFW_PRESS;
    if (!left && !middle && !right) return;
    int modifier = glfwGetKey(w, GLFW_KEY_LEFT_SHIFT) == GLFW_PRESS ||
                   glfwGetKey(w, GLFW_KEY_RIGHT_SHIFT) == GLFW_PRESS ||
                   glfwGetKey(w, GLFW_KEY_LEFT_CONTROL) == GLFW_PRESS ||
                   glfwGetKey(w, GLFW_KEY_RIGHT_CONTROL) == GLFW_PRESS;
    glfwGetWindowSize(w, &width, &height);
    if (height <= 0) return;
    push_event(EVENT_DRAG, dx / height, dy / height, (middle || right || modifier) ? 1.0 : 0.0);
}

static void on_scroll(GLFWwindow *w, double x, double y) {
    (void)w;
    (void)x;
    push_event(EVENT_SCROLL, y, 0.0, 0.0);
}

static void on_key(GLFWwindow *w, int key, int scancode, int action, int mods) {
    (void)w;
    (void)scancode;
    (void)mods;
    if (action != GLFW_RELEASE) push_event(EVENT_KEY, (double)key, 0.0, 0.0);
}

static void on_refresh(GLFWwindow *w) {
    (void)w;
    push_event(EVENT_REDRAW, 0.0, 0.0, 0.0);
}

static void on_resize(GLFWwindow *w, int width, int height) {
    (void)w;
    push_event(EVENT_REDRAW, (double)width, (double)height, 0.0);
}

static GLuint compile(const char *vertex, const char *fragment) {
    GLuint parts[2], linked = glCreateProgram();
    const char *source[2] = {vertex, fragment};
    GLenum kind[2] = {GL_VERTEX_SHADER, GL_FRAGMENT_SHADER};
    for (int i = 0; i < 2; i++) {
        parts[i] = glCreateShader(kind[i]);
        glShaderSource(parts[i], 1, &source[i], NULL);
        glCompileShader(parts[i]);
        glAttachShader(linked, parts[i]);
    }
    glLinkProgram(linked);
    for (int i = 0; i < 2; i++) glDeleteShader(parts[i]);
    GLint ok = 0;
    glGetProgramiv(linked, GL_LINK_STATUS, &ok);
    return ok ? linked : 0;
}

void rf_close(void);

/* 0 on success, -1 no display or GLFW, -2 no OpenGL 3.3, -3 shaders, -4 already open */
int32_t rf_open(const uint8_t *title, size_t title_length, int32_t width, int32_t height, int32_t visible) {
    if (window) return -4;
    char name[256];
    size_t n = title_length < sizeof(name) - 1 ? title_length : sizeof(name) - 1;
    memcpy(name, title, n);
    name[n] = 0;
    if (!glfwInit()) return -1;
    glfwWindowHint(GLFW_CONTEXT_VERSION_MAJOR, 3);
    glfwWindowHint(GLFW_CONTEXT_VERSION_MINOR, 3);
    glfwWindowHint(GLFW_OPENGL_PROFILE, GLFW_OPENGL_CORE_PROFILE);
    glfwWindowHint(GLFW_OPENGL_FORWARD_COMPAT, GL_TRUE);
    glfwWindowHint(GLFW_SAMPLES, 4);
    glfwWindowHint(GLFW_VISIBLE, visible ? GLFW_TRUE : GLFW_FALSE);
    window = glfwCreateWindow(width, height, name, NULL, NULL);
    if (!window) {
        glfwTerminate();
        return -2;
    }
    glfwMakeContextCurrent(window);
    if (!gladLoadGL(glfwGetProcAddress)) {
        glfwDestroyWindow(window);
        window = NULL;
        return -2;
    }
    glfwSwapInterval(1);
    glfwSetCursorPosCallback(window, on_cursor);
    glfwSetScrollCallback(window, on_scroll);
    glfwSetKeyCallback(window, on_key);
    glfwSetWindowRefreshCallback(window, on_refresh);
    glfwSetFramebufferSizeCallback(window, on_resize);
    program = compile(VERTEX, FRAGMENT);
    backdrop = compile(BACKDROP_VERTEX, BACKDROP_FRAGMENT);
    if (!program || !backdrop) {
        rf_close();
        return -3;
    }
    u_mvp = glGetUniformLocation(program, "mvp");
    u_normal = glGetUniformLocation(program, "normal_matrix");
    u_point_size = glGetUniformLocation(program, "point_size");
    u_lit = glGetUniformLocation(program, "lit");
    u_points = glGetUniformLocation(program, "points");
    u_flat = glGetUniformLocation(program, "flat_color");
    u_override = glGetUniformLocation(program, "override_color");
    u_top = glGetUniformLocation(backdrop, "top");
    u_bottom = glGetUniformLocation(backdrop, "bottom");
    glGenVertexArrays(1, &empty_vao);
    glEnable(GL_PROGRAM_POINT_SIZE);
    glEnable(GL_MULTISAMPLE);
    event_head = event_tail = 0;
    glfwGetCursorPos(window, &last_x, &last_y);
    return 0;
}

void rf_clear_scene(void) {
    for (size_t i = 0; i < mesh_count; i++) {
        glDeleteVertexArrays(1, &meshes[i].vao);
        glDeleteBuffers(1, &meshes[i].vbo);
        if (meshes[i].indexed) glDeleteBuffers(1, &meshes[i].ibo);
    }
    mesh_count = 0;
}

static void drop_targets(void) {
    if (!fbo) return;
    glDeleteFramebuffers(1, &fbo);
    glDeleteFramebuffers(1, &resolve_fbo);
    glDeleteRenderbuffers(1, &fbo_color);
    glDeleteRenderbuffers(1, &fbo_depth);
    glDeleteRenderbuffers(1, &resolve_color);
    fbo = 0;
    fbo_width = fbo_height = 0;
}

void rf_close(void) {
    if (!window) return;
    rf_clear_scene();
    free(meshes);
    meshes = NULL;
    mesh_capacity = 0;
    drop_targets();
    glfwDestroyWindow(window);
    window = NULL;
    /* GLFW stays initialised: reconnecting to the display for every window is slow, and fails
       while an X server that just lost its last client is resetting. */
}

/*
 * Uploads geometry. vertices: nine floats each (position, normal, color).
 * kind: 0 points, 1 lines, 2 triangles. Returns a handle, or -1.
 */
int32_t rf_add(int32_t kind, const float *vertices, size_t floats, const uint32_t *indices, size_t index_count) {
    if (!window) return -1;
    if (mesh_count == mesh_capacity) {
        size_t wanted = mesh_capacity ? mesh_capacity * 2 : 16;
        struct mesh *grown = realloc(meshes, wanted * sizeof(*grown));
        if (!grown) return -1;
        meshes = grown;
        mesh_capacity = wanted;
    }
    struct mesh *m = &meshes[mesh_count];
    size_t vertex_count = floats / 9;
    for (size_t i = 0; i < index_count; i++)
        if (indices[i] >= vertex_count) return -1;
    m->mode = kind == 0 ? GL_POINTS : kind == 1 ? GL_LINES : GL_TRIANGLES;
    m->indexed = index_count > 0;
    m->count = (GLsizei)(m->indexed ? index_count : vertex_count);
    glGenVertexArrays(1, &m->vao);
    glBindVertexArray(m->vao);
    glGenBuffers(1, &m->vbo);
    glBindBuffer(GL_ARRAY_BUFFER, m->vbo);
    glBufferData(GL_ARRAY_BUFFER, (GLsizeiptr)(floats * sizeof(float)), vertices, GL_STATIC_DRAW);
    for (int a = 0; a < 3; a++) {
        glEnableVertexAttribArray(a);
        glVertexAttribPointer(a, 3, GL_FLOAT, GL_FALSE, 9 * sizeof(float), (void *)(a * 3 * sizeof(float)));
    }
    if (m->indexed) {
        glGenBuffers(1, &m->ibo);
        glBindBuffer(GL_ELEMENT_ARRAY_BUFFER, m->ibo);
        glBufferData(GL_ELEMENT_ARRAY_BUFFER, (GLsizeiptr)(index_count * sizeof(uint32_t)), indices, GL_STATIC_DRAW);
    }
    glBindVertexArray(0);
    return (int32_t)mesh_count++;
}

static int make_targets(int width, int height) {
    if (fbo && width == fbo_width && height == fbo_height) return 1;
    drop_targets();
    GLint samples = 0;
    glGetIntegerv(GL_MAX_SAMPLES, &samples);
    if (samples > 8) samples = 8;
    glGenFramebuffers(1, &fbo);
    glGenRenderbuffers(1, &fbo_color);
    glGenRenderbuffers(1, &fbo_depth);
    glBindRenderbuffer(GL_RENDERBUFFER, fbo_color);
    glRenderbufferStorageMultisample(GL_RENDERBUFFER, samples, GL_RGBA8, width, height);
    glBindRenderbuffer(GL_RENDERBUFFER, fbo_depth);
    glRenderbufferStorageMultisample(GL_RENDERBUFFER, samples, GL_DEPTH_COMPONENT24, width, height);
    glBindFramebuffer(GL_FRAMEBUFFER, fbo);
    glFramebufferRenderbuffer(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_RENDERBUFFER, fbo_color);
    glFramebufferRenderbuffer(GL_FRAMEBUFFER, GL_DEPTH_ATTACHMENT, GL_RENDERBUFFER, fbo_depth);
    int ok = glCheckFramebufferStatus(GL_FRAMEBUFFER) == GL_FRAMEBUFFER_COMPLETE;
    glGenFramebuffers(1, &resolve_fbo);
    glGenRenderbuffers(1, &resolve_color);
    glBindRenderbuffer(GL_RENDERBUFFER, resolve_color);
    glRenderbufferStorage(GL_RENDERBUFFER, GL_RGBA8, width, height);
    glBindFramebuffer(GL_FRAMEBUFFER, resolve_fbo);
    glFramebufferRenderbuffer(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_RENDERBUFFER, resolve_color);
    ok = ok && glCheckFramebufferStatus(GL_FRAMEBUFFER) == GL_FRAMEBUFFER_COMPLETE;
    fbo_width = width;
    fbo_height = height;
    if (!ok) drop_targets();
    return ok;
}

/*
 * Starts a frame and paints the background. A positive size draws off screen at that size,
 * otherwise into the window. colors: top rgb, bottom rgb. Returns 0 on success.
 */
int32_t rf_begin(int32_t width, int32_t height, const float *colors, size_t count) {
    if (!window || count < 6) return -1;
    offscreen = width > 0 && height > 0;
    if (offscreen) {
        if (!make_targets(width, height)) return -1;
        glBindFramebuffer(GL_FRAMEBUFFER, fbo);
        target_width = width;
        target_height = height;
    } else {
        glBindFramebuffer(GL_FRAMEBUFFER, 0);
        glfwGetFramebufferSize(window, &target_width, &target_height);
    }
    glViewport(0, 0, target_width, target_height);
    glDisable(GL_DEPTH_TEST);
    glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT);
    glPolygonMode(GL_FRONT_AND_BACK, GL_FILL);
    glUseProgram(backdrop);
    glUniform3fv(u_top, 1, colors);
    glUniform3fv(u_bottom, 1, colors + 3);
    glBindVertexArray(empty_vao);
    glDrawArrays(GL_TRIANGLES, 0, 3);
    glEnable(GL_DEPTH_TEST);
    glDepthFunc(GL_LEQUAL);
    return 0;
}

/*
 * u: mvp (16, column major), normal matrix (9), point size, lit, wireframe, flat color flag,
 * flat r, g, b, polygon offset.
 */
void rf_draw(int32_t handle, const float *u, size_t count) {
    if (!window || handle < 0 || (size_t)handle >= mesh_count || count < 33) return;
    struct mesh *m = &meshes[handle];
    glUseProgram(program);
    glUniformMatrix4fv(u_mvp, 1, GL_FALSE, u);
    glUniformMatrix3fv(u_normal, 1, GL_FALSE, u + 16);
    float scale = 1.0f, unused = 1.0f;
    /* sizes are in screen units: high density screens have several pixels in each */
    if (!offscreen) glfwGetWindowContentScale(window, &scale, &unused);
    glUniform1f(u_point_size, u[25] * scale);
    glUniform1i(u_lit, u[26] > 0.5f);
    glUniform1i(u_points, m->mode == GL_POINTS);
    glUniform1i(u_flat, u[28] > 0.5f);
    glUniform3f(u_override, u[29], u[30], u[31]);
    glPolygonMode(GL_FRONT_AND_BACK, u[27] > 0.5f ? GL_LINE : GL_FILL);
    if (u[32] > 0.5f) {
        glEnable(GL_POLYGON_OFFSET_FILL);
        glPolygonOffset(1.0f, 1.0f);
    } else {
        glDisable(GL_POLYGON_OFFSET_FILL);
    }
    glBindVertexArray(m->vao);
    if (m->indexed)
        glDrawElements(m->mode, m->count, GL_UNSIGNED_INT, 0);
    else
        glDrawArrays(m->mode, 0, m->count);
}

int32_t rf_width(void) { return target_width; }
int32_t rf_height(void) { return target_height; }

/* Copies the last frame as RGBA rows, top row first. Returns 0 on success. */
int32_t rf_read(uint8_t *pixels, size_t length) {
    size_t row = (size_t)target_width * 4;
    if (!window || length < row * (size_t)target_height) return -1;
    if (offscreen) {
        glBindFramebuffer(GL_READ_FRAMEBUFFER, fbo);
        glBindFramebuffer(GL_DRAW_FRAMEBUFFER, resolve_fbo);
        glBlitFramebuffer(0, 0, target_width, target_height, 0, 0, target_width, target_height,
                          GL_COLOR_BUFFER_BIT, GL_NEAREST);
        glBindFramebuffer(GL_READ_FRAMEBUFFER, resolve_fbo);
    } else {
        glBindFramebuffer(GL_READ_FRAMEBUFFER, 0);
        glReadBuffer(GL_BACK);
    }
    glPixelStorei(GL_PACK_ALIGNMENT, 1);
    glReadPixels(0, 0, target_width, target_height, GL_RGBA, GL_UNSIGNED_BYTE, pixels);
    uint8_t *spare = malloc(row);
    if (!spare) return -1;
    for (int y = 0; y < target_height / 2; y++) {
        uint8_t *a = pixels + row * (size_t)y;
        uint8_t *b = pixels + row * (size_t)(target_height - 1 - y);
        memcpy(spare, a, row);
        memcpy(a, b, row);
        memcpy(b, spare, row);
    }
    free(spare);
    for (size_t i = 3; i < row * (size_t)target_height; i += 4) pixels[i] = 255;
    return 0;
}

void rf_swap(void) {
    if (window) glfwSwapBuffers(window);
}

/* Waits for input. Returns 0 once the window was asked to close. */
int32_t rf_wait(void) {
    if (!window || glfwWindowShouldClose(window)) return 0;
    if (event_head == event_tail) glfwWaitEvents();
    return !glfwWindowShouldClose(window);
}

/* The next input event: returns its kind (0 when there is none) and fills three numbers. */
int32_t rf_event(double *out, size_t count) {
    if (event_head == event_tail || count < 3) return EVENT_NONE;
    struct event e = events[event_head];
    event_head = (event_head + 1) % MAX_EVENTS;
    out[0] = e.a;
    out[1] = e.b;
    out[2] = e.c;
    return e.kind;
}
