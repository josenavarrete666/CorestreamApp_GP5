import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_localizations/flutter_localizations.dart';

import '../core/theme.dart';
import '../data/api_error.dart';
import '../ui/auth_layout.dart';
import 'platform_api.dart';

/// Panel de plataforma: empresas y alta inicial. No hay vistas de contenido empresarial.
class PlatformApp extends StatefulWidget {
  const PlatformApp({super.key, required this.api, required this.appOrigin, this.openAppSignIn});
  final PlatformApi api;
  final String appOrigin;
  final VoidCallback? openAppSignIn;

  @override
  State<PlatformApp> createState() => _PlatformAppState();
}

class _PlatformAppState extends State<PlatformApp> {
  PlatformProfile? _profile;
  bool _restoring = true;
  bool _signingOut = false;
  String? _notice;

  @override
  void initState() {
    super.initState();
    widget.api.onSessionLost = () {
      if (!_restoring && !_signingOut) {
        _requireSignIn('La sesión expiró. Inicia sesión nuevamente.');
      }
    };
    unawaited(_restore());
  }

  Future<void> _restore() async {
    try {
      final profile = await widget.api.restore();
      if (mounted) setState(() => _profile = profile);
    } on ApiError catch (error) {
      if (error.status == 401 || error.status == 403) {
        _requireSignIn();
      } else if (mounted) {
        setState(() => _notice = error.message);
      }
    } finally {
      if (mounted) setState(() => _restoring = false);
    }
  }

  Future<void> _logout() async {
    if (_signingOut) return;
    _signingOut = true;
    try {
      await widget.api.logout();
      _requireSignIn();
    } on ApiError catch (error) {
      if (mounted) setState(() { _profile = null; _notice = error.message; });
    } finally {
      _signingOut = false;
    }
  }

  void _requireSignIn([String? notice]) {
    if (!mounted) return;
    setState(() { _profile = null; _notice = notice; });
    widget.openAppSignIn?.call();
  }

  Widget _signInScreen() {
    final openAppSignIn = widget.openAppSignIn;
    if (openAppSignIn == null) {
      return PlatformLoginScreen(
        api: widget.api,
        notice: _notice,
        onSignedIn: (profile) => setState(() { _profile = profile; _notice = null; }),
      );
    }
    return AuthLayout(
      subtitle: 'Acceso general de CoreStream',
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          if (_notice case final notice?) ...[
            AuthNotice(notice),
            const SizedBox(height: 12),
          ],
          FilledButton(onPressed: openAppSignIn, child: const Text('Ir al inicio de sesión')),
        ],
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      key: ValueKey(_profile?.id),
      title: 'CoreStream Plataforma',
      locale: const Locale('es'),
      supportedLocales: const [Locale('es')],
      localizationsDelegates: GlobalMaterialLocalizations.delegates,
      debugShowCheckedModeBanner: false,
      theme: buildTheme(Brightness.light),
      darkTheme: buildTheme(Brightness.dark),
      home: _restoring
          ? const Scaffold(body: Center(child: CircularProgressIndicator(semanticsLabel: 'Recuperando sesión')))
          : _profile == null
              ? _signInScreen()
              : CompaniesScreen(api: widget.api, profile: _profile!, appOrigin: widget.appOrigin, onLogout: _logout),
    );
  }
}

class PlatformLoginScreen extends StatefulWidget {
  const PlatformLoginScreen({super.key, required this.api, required this.onSignedIn, this.notice});
  final PlatformApi api;
  final String? notice;
  final void Function(PlatformProfile) onSignedIn;

  @override
  State<PlatformLoginScreen> createState() => _PlatformLoginScreenState();
}

class _PlatformLoginScreenState extends State<PlatformLoginScreen> {
  final _email = TextEditingController();
  final _password = TextEditingController();
  bool _busy = false;
  String? _error;

  Future<void> _submit() async {
    setState(() { _busy = true; _error = null; });
    try {
      widget.onSignedIn(await widget.api.login(_email.text, _password.text));
    } on ApiError catch (error) {
      if (mounted) setState(() => _error = error.status == 401 ? 'Credenciales de plataforma incorrectas.' : error.message);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  void dispose() { _email.dispose(); _password.dispose(); super.dispose(); }

  @override
  Widget build(BuildContext context) {
    return AuthLayout(
      subtitle: 'Panel de plataforma',
      child: AutofillGroup(child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        if (widget.notice != null) ...[AuthNotice(widget.notice!), const SizedBox(height: 12)],
        TextField(key: const Key('platform_email'), controller: _email, enabled: !_busy,
            autofillHints: const [AutofillHints.username], keyboardType: TextInputType.emailAddress,
            decoration: const InputDecoration(labelText: 'Correo')),
        const SizedBox(height: 12),
        TextField(key: const Key('platform_password'), controller: _password, enabled: !_busy, obscureText: true,
            autofillHints: const [AutofillHints.password], onSubmitted: (_) => _busy ? null : _submit(),
            decoration: const InputDecoration(labelText: 'Contraseña')),
        if (_error != null) ...[const SizedBox(height: 12), AuthNotice(_error!, error: true)],
        const SizedBox(height: 16),
        FilledButton(key: const Key('platform_login'), onPressed: _busy ? null : _submit,
            child: Text(_busy ? 'Ingresando…' : 'Ingresar')),
      ])),
    );
  }
}

String _statusLabel(PlatformCompany c) => c.active ? 'Activa' : 'Suspendida';
String _onboardingLabel(PlatformCompany c) => c.pending ? 'Alta pendiente' : 'Alta completada';
String _planLabel(String plan) => plan == 'PROFESSIONAL' ? 'Profesional' : 'Básico';

bool _ambiguous(ApiError error) =>
    error.kind == ApiErrorKind.network || error.kind == ApiErrorKind.server || error.kind == ApiErrorKind.contract;

class CompaniesScreen extends StatefulWidget {
  const CompaniesScreen({super.key, required this.api, required this.profile, required this.appOrigin, required this.onLogout});
  final PlatformApi api;
  final PlatformProfile profile;
  final String appOrigin;
  final VoidCallback onLogout;

  @override
  State<CompaniesScreen> createState() => _CompaniesScreenState();
}

class _CompaniesScreenState extends State<CompaniesScreen> {
  static const _pageSize = 50;
  final List<PlatformCompany> _items = [];
  int _total = 0;
  String? _status, _error;
  bool _loading = true;
  String _query = '';
  int _requestId = 0;
  Timer? _searchDelay;

  @override
  void initState() { super.initState(); unawaited(_load()); }

  @override
  void dispose() {
    _searchDelay?.cancel();
    super.dispose();
  }

  Future<void> _load({bool more = false}) async {
    _searchDelay?.cancel();
    final request = ++_requestId;
    setState(() { _loading = true; _error = null; });
    try {
      final page = await widget.api.companies(
        skip: more ? _items.length : 0, limit: _pageSize, status: _status, search: _query,
      );
      if (!mounted || request != _requestId) return;
      setState(() {
        if (!more) _items.clear();
        _items.addAll(page.items);
        _total = page.total;
      });
    } on ApiError catch (error) {
      if (mounted && request == _requestId) setState(() => _error = error.message);
    } finally {
      if (mounted && request == _requestId) setState(() => _loading = false);
    }
  }

  Future<void> _create() async {
    final issued = await showDialog<IssuedInvitation>(context: context,
        builder: (_) => _CreateCompanyDialog(api: widget.api));
    if (mounted) await _load();
    if (issued != null && mounted) await showInvitation(context, issued, widget.appOrigin);
  }

  Future<void> _open(PlatformCompany company) async {
    await Navigator.of(context).push(MaterialPageRoute<void>(builder: (_) =>
        CompanyDetailScreen(api: widget.api, id: company.id, appOrigin: widget.appOrigin)));
    if (mounted) await _load();
  }

  void _search(String value) {
    final query = value.trim();
    if (query == _query) return;
    _searchDelay?.cancel();
    _requestId++;
    setState(() {
      _query = query;
      _items.clear();
      _total = 0;
      _loading = true;
    });
    _searchDelay = Timer(const Duration(milliseconds: 280), _load);
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Empresas'), actions: [
        Padding(padding: const EdgeInsets.symmetric(horizontal: 8),
            child: Center(child: Text(widget.profile.fullName, key: const Key('platform_operator')))),
        IconButton(tooltip: 'Actualizar', icon: const Icon(Icons.refresh), onPressed: _loading ? null : _load),
        IconButton(key: const Key('platform_logout'), tooltip: 'Salir', icon: const Icon(Icons.logout), onPressed: widget.onLogout),
      ]),
      floatingActionButton: FloatingActionButton.extended(key: const Key('company_new'), onPressed: _loading ? null : _create,
          icon: const Icon(Icons.add), label: const Text('Nueva empresa')),
      body: Center(child: ConstrainedBox(constraints: const BoxConstraints(maxWidth: 860), child: Column(children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(12, 12, 12, 0),
          child: TextField(
            key: const Key('company_search'),
            maxLength: 255,
            textInputAction: TextInputAction.search,
            decoration: const InputDecoration(
              labelText: 'Buscar por nombre o código', prefixIcon: Icon(Icons.search), counterText: '',
            ),
            onChanged: _search,
            onSubmitted: (_) => _load(),
          ),
        ),
        Padding(padding: const EdgeInsets.all(12), child: Row(children: [
          DropdownButton<String?>(key: const Key('company_filter'), value: _status, items: const [
            DropdownMenuItem(value: null, child: Text('Todas')),
            DropdownMenuItem(value: 'ACTIVE', child: Text('Activas')),
            DropdownMenuItem(value: 'SUSPENDED', child: Text('Suspendidas')),
          ], onChanged: (value) { setState(() => _status = value); unawaited(_load()); }),
          const Spacer(),
          Text('$_total en total', key: const Key('company_total')),
        ])),
        if (_error != null) Padding(padding: const EdgeInsets.all(12), child: Column(children: [
          AuthNotice(_error!, error: true),
          TextButton(onPressed: _load, child: const Text('Reintentar')),
        ])),
        Expanded(child: _loading && _items.isEmpty
            ? const Center(child: CircularProgressIndicator(semanticsLabel: 'Cargando empresas'))
            : _items.isEmpty && _error == null
                ? Center(child: Text(_query.isEmpty ? 'No hay empresas para este filtro.'
                    : 'No hay empresas que coincidan con la búsqueda.', key: const Key('company_empty')))
                : ListView.builder(itemCount: _items.length + (_items.length < _total ? 1 : 0), itemBuilder: (context, index) {
                    if (index == _items.length) {
                      return TextButton(onPressed: _loading ? null : () => _load(more: true), child: const Text('Cargar más'));
                    }
                    final company = _items[index];
                    final status = company.active && company.pending ? _onboardingLabel(company) : _statusLabel(company);
                    return ListTile(key: Key('company_${company.code}'), title: Text(company.name),
                        subtitle: Text('${company.code} · ${_planLabel(company.plan)} · $status'),
                        trailing: const Icon(Icons.chevron_right), onTap: () => _open(company));
                  })),
      ]))),
    );
  }
}

/// Código sugerido a partir del nombre: minúsculas, sin acentos, con guiones, de 3 a 63
/// caracteres y empezando por letra o dígito (el mismo patrón que valida el backend).
/// Vacío si el nombre no alcanza para formar uno.
String suggestCompanyCode(String name) {
  const folded = {'á': 'a', 'é': 'e', 'í': 'i', 'ó': 'o', 'ú': 'u', 'ü': 'u', 'ñ': 'n'};
  final base = name.toLowerCase().split('').map((c) => folded[c] ?? c).join();
  var code = base.replaceAll(RegExp(r'[^a-z0-9]+'), '-').replaceAll(RegExp(r'^-+|-+$'), '');
  if (code.length > 63) code = code.substring(0, 63).replaceAll(RegExp(r'-+$'), '');
  return code.length >= 3 ? code : '';
}

class _CreateCompanyDialog extends StatefulWidget {
  const _CreateCompanyDialog({required this.api});
  final PlatformApi api;
  @override
  State<_CreateCompanyDialog> createState() => _CreateCompanyDialogState();
}

class _CreateCompanyDialogState extends State<_CreateCompanyDialog> {
  final _name = TextEditingController();
  final _code = TextEditingController();
  final _email = TextEditingController();
  String _plan = 'BASIC';
  bool _busy = false;
  bool _codeEdited = false;
  String? _error;

  // Mientras el código no se edite a mano, sigue al nombre.
  void _nameChanged(String value) {
    if (_codeEdited) return;
    _code.text = suggestCompanyCode(value);
  }

  Future<void> _submit() async {
    setState(() { _busy = true; _error = null; });
    final code = _code.text.trim();
    try {
      final issued = await widget.api.create(_name.text.trim(), code, _email.text.trim(), _plan);
      if (mounted) Navigator.of(context).pop(issued);
    } on ApiError catch (error) {
      if (!mounted) return;
      // Resultado desconocido: reconsultar por código; nunca repetir el POST solo.
      var message = error.message;
      if (_ambiguous(error)) {
        message = 'No se pudo confirmar el resultado.';
        try {
          final page = await widget.api.companies(code: code, limit: 1);
          message = page.items.isNotEmpty
              ? 'La empresa $code ya existe. Ciérrala y reemite la invitación desde su detalle.'
              : 'La empresa $code no se creó. Puedes volver a intentar.';
        } on ApiError { /* Sigue siendo ambiguo y visible. */ }
      }
      if (mounted) setState(() => _error = message);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  void dispose() { _name.dispose(); _code.dispose(); _email.dispose(); super.dispose(); }

  @override
  Widget build(BuildContext context) {
    return AlertDialog(
      title: const Text('Nueva empresa'),
      content: SizedBox(width: 420, child: Column(mainAxisSize: MainAxisSize.min, children: [
        TextField(key: const Key('company_name'), controller: _name, enabled: !_busy, onChanged: _nameChanged,
            decoration: const InputDecoration(labelText: 'Nombre')),
        TextField(key: const Key('company_code'), controller: _code, enabled: !_busy,
            onChanged: (value) => _codeEdited = value.isNotEmpty && value != suggestCompanyCode(_name.text),
            decoration: const InputDecoration(labelText: 'Código', helperText: 'Se sugiere desde el nombre. Minúsculas, dígitos y guion. No se puede cambiar.')),
        TextField(key: const Key('company_admin_email'), controller: _email, enabled: !_busy,
            decoration: const InputDecoration(labelText: 'Correo del primer ADMIN')),
        const SizedBox(height: 12),
        Row(children: [
          const Text('Plan'),
          const SizedBox(width: 12),
          for (final plan in const ['BASIC', 'PROFESSIONAL']) ...[
            ChoiceChip(key: Key('company_plan_$plan'), label: Text(_planLabel(plan)), selected: _plan == plan,
                onSelected: _busy ? null : (_) => setState(() => _plan = plan)),
            const SizedBox(width: 8),
          ],
        ]),
        if (_error != null) ...[const SizedBox(height: 12), AuthNotice(_error!, error: true)],
      ])),
      actions: [
        TextButton(onPressed: _busy ? null : () => Navigator.of(context).pop(), child: const Text('Cancelar')),
        FilledButton(key: const Key('company_submit'), onPressed: _busy ? null : _submit, child: const Text('Crear')),
      ],
    );
  }
}

Future<void> showInvitation(BuildContext context, IssuedInvitation issued, String appOrigin) {
  final link = '$appOrigin${issued.invitePath}';
  return showDialog<void>(context: context, barrierDismissible: false, builder: (dialog) => AlertDialog(
    title: const Text('Invitación del primer ADMIN'),
    content: SizedBox(width: 480, child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
      Text(issued.emailSent ? 'Se envió el correo de invitación.' : 'No se envió correo: comparte el enlace por un canal seguro.',
          key: const Key('invitation_email_state')),
      const SizedBox(height: 8),
      const Text('Este enlace se muestra una sola vez.'),
      const SizedBox(height: 8),
      // SelectableText no expone su contenido a lectores de pantalla en web.
      Semantics(label: 'Enlace de invitación: $link', child: SelectableText(link, key: const Key('invitation_link'))),
      const SizedBox(height: 8),
      Text('Caduca: ${issued.expiresAt}'),
    ])),
    actions: [
      TextButton(onPressed: () => Clipboard.setData(ClipboardData(text: link)), child: const Text('Copiar')),
      FilledButton(key: const Key('invitation_close'), onPressed: () => Navigator.of(dialog).pop(), child: const Text('Cerrar')),
    ],
  ));
}

class CompanyDetailScreen extends StatefulWidget {
  const CompanyDetailScreen({super.key, required this.api, required this.id, required this.appOrigin});
  final PlatformApi api;
  final String id, appOrigin;
  @override
  State<CompanyDetailScreen> createState() => _CompanyDetailScreenState();
}

class _CompanyDetailScreenState extends State<CompanyDetailScreen> {
  final _name = TextEditingController();
  PlatformCompany? _company;
  bool _busy = true;
  String? _error;

  @override
  void initState() { super.initState(); unawaited(_reload()); }

  void _adopt(PlatformCompany company) { _company = company; _name.text = company.name; }

  Future<void> _reload() async {
    setState(() { _busy = true; _error = null; });
    try {
      final company = await widget.api.company(widget.id);
      if (mounted) setState(() => _adopt(company));
    } on ApiError catch (error) {
      if (mounted) setState(() => _error = error.message);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  /// El estado mostrado siempre procede del servidor, incluso tras un fallo ambiguo.
  Future<void> _mutate(Future<void> Function() action) async {
    setState(() { _busy = true; _error = null; });
    try {
      await action();
    } on ApiError catch (error) {
      if (!mounted) return;
      setState(() => _error = error.message);
      if (_ambiguous(error)) {
        final message = error.message;
        await _reload();
        if (mounted) setState(() => _error = '$message Estado reconsultado; revisa antes de repetir.');
      }
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _changePlan(PlatformCompany company) async {
    final target = company.plan == 'BASIC' ? 'PROFESSIONAL' : 'BASIC';
    final confirmed = await showDialog<bool>(context: context, builder: (dialog) => AlertDialog(
      title: Text('Cambiar a plan ${_planLabel(target)}'),
      content: Text(target == 'BASIC'
          ? 'La empresa perderá incidencias, soporte, reuniones, documentos y analítica. Sus datos se conservan.'
          : 'La empresa tendrá acceso a incidencias, soporte, reuniones, documentos y analítica.'),
      actions: [
        TextButton(onPressed: () => Navigator.of(dialog).pop(false), child: const Text('Cancelar')),
        FilledButton(key: const Key('company_plan_confirm'), onPressed: () => Navigator.of(dialog).pop(true), child: const Text('Confirmar')),
      ],
    ));
    if (confirmed != true) return;
    await _mutate(() async {
      final updated = await widget.api.setPlan(company.id, target);
      if (mounted) setState(() => _adopt(updated));
    });
  }

  Future<void> _toggle(PlatformCompany company) async {
    final suspend = company.active;
    final confirmed = await showDialog<bool>(context: context, builder: (dialog) => AlertDialog(
      title: Text(suspend ? 'Suspender empresa' : 'Reactivar empresa'),
      content: Text(suspend
          ? 'Sus usuarios perderán el acceso y sus dispositivos push quedarán desvinculados.'
          : 'Sus usuarios deberán iniciar sesión de nuevo. Los dispositivos no se reactivan solos.'),
      actions: [
        TextButton(onPressed: () => Navigator.of(dialog).pop(false), child: const Text('Cancelar')),
        FilledButton(key: const Key('company_confirm'), onPressed: () => Navigator.of(dialog).pop(true), child: const Text('Confirmar')),
      ],
    ));
    if (confirmed != true) return;
    await _mutate(() async {
      final updated = await widget.api.setSuspended(company.id, suspend);
      if (mounted) setState(() => _adopt(updated));
    });
  }

  @override
  void dispose() { _name.dispose(); super.dispose(); }

  @override
  Widget build(BuildContext context) {
    final company = _company;
    return Scaffold(
      appBar: AppBar(title: Text(company?.name ?? 'Empresa')),
      body: Center(child: ConstrainedBox(constraints: const BoxConstraints(maxWidth: 560), child: ListView(padding: const EdgeInsets.all(20), children: [
        if (_error != null) ...[AuthNotice(_error!, error: true), const SizedBox(height: 12)],
        if (company == null && _busy) const Center(child: CircularProgressIndicator(semanticsLabel: 'Cargando empresa')),
        if (company != null) ...[
          Text('Código: ${company.code}', key: const Key('detail_code')),
          const SizedBox(height: 6),
          Text('Estado: ${_statusLabel(company)}', key: const Key('detail_status')),
          const SizedBox(height: 6),
          Text(_onboardingLabel(company), key: const Key('detail_onboarding')),
          const SizedBox(height: 6),
          Text('Plan: ${_planLabel(company.plan)}', key: const Key('detail_plan')),
          Align(alignment: Alignment.centerLeft, child: OutlinedButton(key: const Key('detail_plan_change'),
              onPressed: _busy ? null : () => _changePlan(company),
              child: Text('Cambiar a ${_planLabel(company.plan == 'BASIC' ? 'PROFESSIONAL' : 'BASIC')}'))),
          const SizedBox(height: 20),
          TextField(key: const Key('detail_name'), controller: _name, enabled: !_busy, decoration: const InputDecoration(labelText: 'Nombre')),
          const SizedBox(height: 8),
          Align(alignment: Alignment.centerRight, child: OutlinedButton(key: const Key('detail_save'), onPressed: _busy ? null : () => _mutate(() async {
            final updated = await widget.api.rename(company.id, _name.text.trim());
            if (mounted) setState(() => _adopt(updated));
          }), child: const Text('Guardar nombre'))),
          const Divider(height: 36),
          if (company.pending && company.active)
            OutlinedButton(key: const Key('detail_reissue'), onPressed: _busy ? null : () => _mutate(() async {
              final issued = await widget.api.reissue(company.id);
              if (!context.mounted) return;
              setState(() => _adopt(issued.company));
              await showInvitation(context, issued, widget.appOrigin);
            }), child: const Text('Reemitir invitación inicial')),
          const SizedBox(height: 12),
          FilledButton(key: const Key('detail_toggle'), onPressed: _busy ? null : () => _toggle(company),
              child: Text(company.active ? 'Suspender empresa' : 'Reactivar empresa')),
        ],
      ]))),
    );
  }
}
