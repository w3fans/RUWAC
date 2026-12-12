/* Independent GTK clipboard owner with a controlled read delay. */
#include <gtk/gtk.h>
#include <glib/gstdio.h>

struct png_offer {
    GdkContentProvider parent;
    GBytes *bytes;
    char *directory;
    gboolean primary;
};

typedef struct png_offer PngOffer;
typedef GdkContentProviderClass PngOfferClass;
G_DEFINE_TYPE(PngOffer, png_offer, GDK_TYPE_CONTENT_PROVIDER)

struct png_write {
    GOutputStream *stream;
    gint64 deadline;
};

static char *path_for(const char *directory, const char *name)
{
    return g_build_filename(directory, name, NULL);
}

static void mark(const char *directory, const char *name)
{
    g_autofree char *path = path_for(directory, name);
    if (!g_file_set_contents(path, "\n", 1, NULL))
        g_error("Could not record fixture event %s", name);
}

static void free_write(gpointer data)
{
    struct png_write *write = data;
    g_object_unref(write->stream);
    g_free(write);
}

static gboolean release_png(gpointer data)
{
    GTask *task = data;
    PngOffer *offer = g_task_get_source_object(task);
    struct png_write *write = g_task_get_task_data(task);
    g_autofree char *release = path_for(offer->directory, "release-png");
    g_autoptr(GError) error = NULL;
    gsize length, written;

    if (g_task_return_error_if_cancelled(task))
        return G_SOURCE_REMOVE;
    if (!g_file_test(release, G_FILE_TEST_EXISTS)) {
        if (g_get_monotonic_time() < write->deadline)
            return G_SOURCE_CONTINUE;
        g_task_return_new_error(task, G_IO_ERROR, G_IO_ERROR_TIMED_OUT,
                                "Fixture PNG read timed out");
        return G_SOURCE_REMOVE;
    }

    const void *png = g_bytes_get_data(offer->bytes, &length);
    if (g_output_stream_write_all(write->stream, png, length, &written,
                                  g_task_get_cancellable(task), &error)) {
        mark(offer->directory, "png-released");
        g_task_return_boolean(task, TRUE);
    } else {
        g_task_return_error(task, g_steal_pointer(&error));
    }
    return G_SOURCE_REMOVE;
}

static void write_png(GdkContentProvider *provider, const char *mime,
                      GOutputStream *stream, int priority, GCancellable *cancellable,
                      GAsyncReadyCallback callback, gpointer data)
{
    PngOffer *offer = (PngOffer *)provider;
    GTask *task = g_task_new(provider, cancellable, callback, data);
    struct png_write *write = g_new0(struct png_write, 1);
    write->stream = g_object_ref(stream);
    write->deadline = g_get_monotonic_time() + 8 * G_TIME_SPAN_SECOND;
    g_task_set_task_data(task, write, free_write);
    g_assert_cmpstr(mime, ==, offer->primary ? "text/plain;charset=utf-8" : "image/png");
    mark(offer->directory, "png-read-started");
    g_timeout_add_full(priority, 20, release_png, task, g_object_unref);
}

static gboolean finish_png(GdkContentProvider *provider, GAsyncResult *result, GError **error)
{
    g_assert(g_task_is_valid(result, provider));
    return g_task_propagate_boolean(G_TASK(result), error);
}

static GdkContentFormats *png_formats(GdkContentProvider *provider)
{
    PngOffer *offer = (PngOffer *)provider;
    const char *mime[] = {offer->primary ? "text/plain;charset=utf-8" : "image/png"};
    return gdk_content_formats_new(mime, G_N_ELEMENTS(mime));
}

static void finalize(GObject *object)
{
    PngOffer *offer = (PngOffer *)object;
    g_bytes_unref(offer->bytes);
    g_free(offer->directory);
    G_OBJECT_CLASS(png_offer_parent_class)->finalize(object);
}

static void png_offer_class_init(PngOfferClass *class)
{
    G_OBJECT_CLASS(class)->finalize = finalize;
    class->ref_formats = png_formats;
    class->write_mime_type_async = write_png;
    class->write_mime_type_finish = finish_png;
}

static void png_offer_init(PngOffer *offer)
{
    (void)offer;
}

static gboolean offer_on_key(GtkEventControllerKey *keys, guint keyval, guint code,
                             GdkModifierType modifiers, gpointer data)
{
    PngOffer *offer = data;
    (void)code;
    (void)modifiers;
    if (keyval != GDK_KEY_F24)
        return FALSE;
    GtkWidget *window = gtk_event_controller_get_widget(GTK_EVENT_CONTROLLER(keys));
    GdkClipboard *clipboard = offer->primary ? gtk_widget_get_primary_clipboard(window)
                                              : gtk_widget_get_clipboard(window);
    g_assert(gdk_clipboard_set_content(clipboard, GDK_CONTENT_PROVIDER(offer)));
    mark(offer->directory, "delayed-png-offered");
    return TRUE;
}

int main(int argc, char **argv)
{
    g_assert(argc == 2 || (argc == 3 && g_str_equal(argv[2], "--primary")));
    gboolean primary = argc == 3;
    g_assert_cmpstr(g_getenv("RUWAC_TEST_MUTTER_INPUT"), ==, "1");
    g_autofree char *payload = path_for(argv[1], primary ? "generated.txt" : "generated.png");
    gchar *content;
    gsize length;
    g_assert(g_file_get_contents(payload, &content, &length, NULL));
    g_assert(length > 0 && length <= 4096);
    gtk_init();
    g_assert_cmpstr(G_OBJECT_TYPE_NAME(gdk_display_get_default()), ==, "GdkWaylandDisplay");
    PngOffer *offer = g_object_new(png_offer_get_type(), NULL);
    offer->directory = g_strdup(argv[1]);
    offer->primary = primary;
    offer->bytes = g_bytes_new_take(content, length);
    GtkWidget *window = gtk_window_new();
    gtk_window_set_title(GTK_WINDOW(window), primary ? "Delayed PRIMARY fixture" : "Delayed PNG fixture");
    gtk_window_set_default_size(GTK_WINDOW(window), 240, 100);
    GtkEventController *keys = gtk_event_controller_key_new();
    g_signal_connect(keys, "key-pressed", G_CALLBACK(offer_on_key), offer);
    gtk_widget_add_controller(window, keys);
    gtk_window_present(GTK_WINDOW(window));
    GMainLoop *loop = g_main_loop_new(NULL, FALSE);
    g_main_loop_run(loop);
    g_main_loop_unref(loop);
    g_object_unref(offer);
    return 0;
}
