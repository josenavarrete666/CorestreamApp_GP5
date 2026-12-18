import 'link_fragment_stub.dart' if (dart.library.js_interop) 'link_fragment_web.dart' as implementation;

/// Quita el fragmento (`#/invite/<token>`) de la URL del navegador al salir de la
/// pantalla de un enlace, para que recargar no vuelva a un enlace ya usado. Solo web.
void clearLinkFragment() => implementation.clearLinkFragment();

/// Vuelve al formulario compartido del mismo sitio.
void openAppSignIn() => implementation.openAppSignIn();
