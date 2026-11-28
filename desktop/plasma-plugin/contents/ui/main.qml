/*
 * WEL Video — plugin de fondo de Plasma para Wallpaper Engine Linux.
 *
 * Reproduce vídeos (MP4/WebM, vía QtMultimedia), GIF (AnimatedImage),
 * páginas web (WebEngineView), imágenes y pases de diapositivas de imágenes
 * dentro del escritorio de Plasma, detrás de los iconos y ventanas.
 *
 * Configuración (grupo [Wallpaper][wel.video][General]):
 *   source    : URL del archivo (file:///...) — modo de un solo fondo
 *   fill      : crop | fit | stretch
 *   sources   : lista JSON de URLs — modo pase de diapositivas
 *   durations : lista JSON de segundos por fondo
 *   fade      : duración del fundido cruzado en ms (0 = cambio directo)
 *
 * Nota: la configuración puede llegar DESPUÉS de crear el componente
 * (carrera de recarga de Plasma); por eso no son bindings directos:
 * se leen en onCompleted, en onConfigurationChanged y con un temporizador de
 * respaldo que se auto-repara hasta que la fuente está cargada.
 */
import QtQuick
import QtMultimedia
import QtWebEngine
import org.kde.plasma.plasmoid

WallpaperItem {
    id: root

    property url source: ""
    property string fill: "crop"

    // ------------------------------------------------------ pase de diapositivas
    property var slides: []          // lista de URLs
    property var slideDurations: []  // segundos por posición
    property int fadeMs: 800
    property int slideIndex: 0
    property int nextIndex: 0
    property bool fadePending: false
    property string slidesKey: ""

    readonly property bool slideMode: root.slides.length > 0
    readonly property int imageFillMode: root.fill === "stretch" ? Image.Stretch :
                                         root.fill === "fit" ? Image.PreserveAspectFit :
                                         Image.PreserveAspectCrop

    readonly property bool isGif: String(root.source).toLowerCase().endsWith(".gif")
    readonly property bool isWeb: {
        var s = String(root.source).toLowerCase();
        return s.endsWith(".html") || s.endsWith(".htm");
    }
    readonly property bool isVideo: {
        var s = String(root.source).toLowerCase();
        return s.endsWith(".mp4") || s.endsWith(".webm") || s.endsWith(".mkv") ||
               s.endsWith(".mov") || s.endsWith(".avi") || s.endsWith(".ogv") ||
               s.endsWith(".m4v");
    }

    // ------------------------------------------------------ configuración
    function parseList(raw) {
        if (raw === undefined || raw === null) return [];
        if (Array.isArray(raw)) return raw;
        var s = String(raw);
        if (s === "" || s === "[]") return [];
        try {
            var v = JSON.parse(s);
            return Array.isArray(v) ? v : [];
        } catch (e) {
            return [];
        }
    }

    function durationAt(i) {
        var d = parseInt(root.slideDurations[i]);
        if (!isFinite(d) || d < 1) d = 30;
        return d * 1000;
    }

    function refreshSource() {
        var f = root.configuration.fill;
        if (f !== undefined && String(f) !== "") {
            root.fill = String(f);
        }

        var rawFade = root.configuration.fade;
        if (rawFade !== undefined && String(rawFade) !== "") {
            var fm = parseInt(rawFade);
            if (isFinite(fm) && fm >= 0) root.fadeMs = fm;
        }

        var sl = parseList(root.configuration.sources);
        var du = parseList(root.configuration.durations);
        var key = JSON.stringify(sl) + "|" + JSON.stringify(du) + "|" + root.fadeMs;

        if (sl.length > 0) {
            // modo pase de diapositivas: el vídeo/imagen/web individual se apaga
            root.source = "";
            if (key !== root.slidesKey) {
                root.slidesKey = key;
                root.slides = sl;
                root.slideDurations = du;
                root.startSlideshow();
            }
            return;
        }

        root.slidesKey = key;
        if (root.slides.length > 0) {
            root.stopSlideshow();
        }

        var s = root.configuration.source;
        if (s !== undefined && String(s) !== "") {
            root.source = s;
        }
    }

    // ------------------------------------------------------ rotación
    function startSlideshow() {
        slideTimer.stop();
        fadeGuard.stop();
        fadeAnim.stop();
        root.fadePending = false;
        root.slideIndex = 0;
        root.nextIndex = 0;
        slideNext.opacity = 0;
        slideNext.source = "";
        slideCur.source = root.slides.length > 0 ? root.slides[0] : "";
        if (root.slides.length > 0) {
            slideTimer.interval = root.durationAt(0);
            slideTimer.start();
        }
    }

    function stopSlideshow() {
        slideTimer.stop();
        fadeGuard.stop();
        fadeAnim.stop();
        root.fadePending = false;
        slideCur.source = "";
        slideNext.source = "";
        slideNext.opacity = 0;
        root.slides = [];
        root.slideDurations = [];
    }

    function advanceSlide() {
        if (root.slides.length < 2) {
            // un solo fondo: se queda fijo
            slideTimer.start();
            return;
        }
        root.nextIndex = (root.slideIndex + 1) % root.slides.length;
        slideNext.source = root.slides[root.nextIndex];
        slideNext.opacity = 0;

        if (root.fadeMs <= 0) {
            root.finishFade();
            return;
        }

        root.fadePending = true;
        if (slideNext.status === Image.Ready) {
            // ya estaba en caché: animar de inmediato
            root.fadePending = false;
            fadeAnim.start();
        } else {
            // esperar a que la imagen esté lista (o al guardián si falla)
            fadeGuard.interval = Math.max(2500, root.fadeMs + 1500);
            fadeGuard.start();
        }
    }

    function finishFade() {
        fadeGuard.stop();
        fadeAnim.stop();
        root.fadePending = false;
        if (root.slides.length === 0) return;
        root.slideIndex = root.nextIndex;
        // ambas capas muestran ya la misma imagen: el intercambio no parpadea
        slideCur.source = root.slides[root.slideIndex];
        slideNext.opacity = 0;
        slideTimer.interval = root.durationAt(root.slideIndex);
        slideTimer.start();
    }

    Component.onCompleted: {
        refreshSource();
    }

    onConfigurationChanged: {
        refreshSource();
    }

    // auto-reparación: si la configuración llega tarde, reintentar
    Timer {
        interval: 600
        running: true
        repeat: true
        onTriggered: {
            if (root.slideMode) {
                if (String(slideCur.source) === "" && root.slides.length > 0) {
                    root.startSlideshow();
                }
            } else if (!root.source) {
                root.refreshSource();
            }
        }
    }

    // temporizador de rotación (no repetitivo: cada fondo tiene su duración)
    Timer {
        id: slideTimer
        repeat: false
        onTriggered: root.advanceSlide()
    }

    // si una imagen tarda demasiado o falla, se cambia igualmente
    Timer {
        id: fadeGuard
        repeat: false
        onTriggered: root.finishFade()
    }

    // ------------------------------------------------------ fondo individual
    MediaPlayer {
        id: player
        autoPlay: true
        loops: MediaPlayer.Infinite
        source: (!root.isGif && !root.isWeb && root.isVideo && root.source != "") ? root.source : ""
        videoOutput: videoOutput
        audioOutput: AudioOutput {
            muted: true
        }
    }

    VideoOutput {
        id: videoOutput
        anchors.fill: parent
        fillMode: root.fill === "stretch" ? VideoOutput.Stretch :
                  root.fill === "fit" ? VideoOutput.PreserveAspectFit :
                  VideoOutput.PreserveAspectCrop
    }

    AnimatedImage {
        id: gifImage
        anchors.fill: parent
        source: root.isGif ? root.source : ""
        fillMode: root.fill === "stretch" ? Image.Stretch :
                  root.fill === "fit" ? Image.PreserveAspectFit :
                  Image.PreserveAspectCrop
        visible: root.isGif && root.source != ""
        playing: visible
        cache: false
    }

    WebEngineView {
        id: webView
        anchors.fill: parent
        url: root.isWeb ? root.source : ""
        visible: root.isWeb && root.source != ""
        audioMuted: true
    }

    Image {
        id: fallback
        anchors.fill: parent
        source: (!root.isGif && !root.isWeb && !root.isVideo) ? root.source : ""
        fillMode: root.imageFillMode
        visible: root.source != "" && !root.isGif && !root.isWeb && !root.isVideo
    }

    // ------------------------------------------------------ pase de diapositivas
    Image {
        id: slideCur
        anchors.fill: parent
        fillMode: root.imageFillMode
        asynchronous: true
        cache: false
        visible: root.slideMode && String(source) !== ""
    }

    Image {
        id: slideNext
        anchors.fill: parent
        fillMode: root.imageFillMode
        asynchronous: true
        cache: false
        opacity: 0
        visible: root.slideMode

        onStatusChanged: {
            if (!root.fadePending) return;
            if (status === Image.Ready) {
                root.fadePending = false;
                fadeAnim.start();
            } else if (status === Image.Error) {
                // no se pudo cargar: se salta sin fundido
                root.finishFade();
            }
        }
    }

    NumberAnimation {
        id: fadeAnim
        target: slideNext
        property: "opacity"
        from: 0
        to: 1
        duration: root.fadeMs
        easing.type: Easing.InOutQuad
        onFinished: root.finishFade()
    }
}
