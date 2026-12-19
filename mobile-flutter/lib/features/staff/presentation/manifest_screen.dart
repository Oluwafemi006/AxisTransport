import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:url_launcher/url_launcher.dart';

import '../../../core/api_client.dart';
import '../../../core/formatters.dart';
import '../../../core/session.dart';
import '../../profile/profile_menu.dart' show siteUrlFromApi;
import 'staff_home_screen.dart' show staffActivityProvider;

/// Billet payé et jamais contrôlé.
bool manifestWaiting(Map<String, dynamic> row) =>
    row['paid'] == true &&
    !const {'CHECKED', 'COMPLETED'}.contains(row['status']);

/// Manifeste d'un départ : qui voyage, retrouver un passager, son billet et son code, puis le valider.
/// Tout vient du serveur ; aucun montant.
class ManifestScreen extends ConsumerStatefulWidget {
  const ManifestScreen({super.key});

  @override
  ConsumerState<ManifestScreen> createState() => _ManifestScreenState();
}

class _ManifestScreenState extends ConsumerState<ManifestScreen> {
  final _query = TextEditingController();
  List<Map<String, dynamic>>? _trips;
  int? _tripId;
  Map<String, dynamic>? _data;
  String? _error;
  bool _onlyWaiting = false;

  @override
  void initState() {
    super.initState();
    _loadTrips();
  }

  @override
  void dispose() {
    _query.dispose();
    super.dispose();
  }

  // Heure du Bénin envoyée par le serveur (« …+01:00 ») : la date se lit telle quelle.
  static String _day(Map<String, dynamic> trip) =>
      '${trip['departure_at']}'.split('T').first;

  static String _label(Map<String, dynamic> trip) {
    final at = DateTime.tryParse('${trip['departure_at']}');
    return '${at == null ? '' : '${formatDateTime(at.toLocal())} · '}${trip['label']}';
  }

  Future<void> _loadTrips() async {
    try {
      final trips = (await ref.read(apiClientProvider).manifestTrips())
          .cast<Map<String, dynamic>>();
      if (!mounted) return;
      // Par défaut : le premier départ d'aujourd'hui (jour du Bénin, UTC+1), sinon le prochain, sinon le dernier passé.
      final today = DateTime.now()
          .toUtc()
          .add(const Duration(hours: 1))
          .toIso8601String()
          .split('T')
          .first;
      final first =
          trips.where((trip) => _day(trip).compareTo(today) >= 0).firstOrNull ??
          trips.lastOrNull;
      setState(() {
        _trips = trips;
        _tripId = first?['id'] as int?;
        _error = null;
      });
      await _load();
    } on ApiException catch (e) {
      if (mounted) setState(() => _error = e.message);
    }
  }

  Future<void> _load() async {
    final id = _tripId;
    if (id == null) return;
    try {
      final data = await ref.read(apiClientProvider).manifest(id);
      // Un autre départ a pu être choisi pendant la réponse.
      if (mounted && id == _tripId) {
        setState(() {
          _data = data;
          _error = null;
        });
      }
    } on ApiException catch (e) {
      if (mounted) setState(() => _error = e.message);
    }
  }

  List<Map<String, dynamic>> get _passengers =>
      (_data?['passengers'] as List? ?? const []).cast<Map<String, dynamic>>();

  List<Map<String, dynamic>> get _shown {
    final term = _query.text.trim().toLowerCase();
    final digits = term.replaceAll(RegExp(r'\D'), '');
    return _passengers
        .where((row) => !_onlyWaiting || manifestWaiting(row))
        .where(
          (row) =>
              term.isEmpty ||
              [
                'name',
                'reference',
                'seat',
                'from',
                'to',
                'boarding',
              ].any((key) => '${row[key]}'.toLowerCase().contains(term)) ||
              (digits.length >= 2 &&
                  '${row['phone']}'
                      .replaceAll(RegExp(r'\D'), '')
                      .contains(digits)),
        )
        .toList();
  }

  void _open(Map<String, dynamic> row) {
    final canCheck =
        ref.read(sessionProvider).user?.role == 'CONTROLLER' &&
        manifestWaiting(row);
    showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      useSafeArea: true,
      builder: (_) => _PassengerSheet(
        row: row,
        tripId: _tripId!,
        canCheck: canCheck,
        onChecked: _load,
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final trips = _trips;
    final seats = _data?['seats'] as Map? ?? const {};
    return Scaffold(
      appBar: AppBar(title: const Text('Manifeste')),
      body: RefreshIndicator(
        onRefresh: trips == null ? _loadTrips : _load,
        child: ListView(
          padding: const EdgeInsets.all(16),
          children: [
            if (_error != null) ...[
              Text(
                _error!,
                style: TextStyle(color: Theme.of(context).colorScheme.error),
              ),
              TextButton(
                onPressed: trips == null ? _loadTrips : _load,
                child: const Text('Réessayer'),
              ),
            ],
            if (trips == null && _error == null)
              const Center(child: CircularProgressIndicator()),
            if (trips != null && trips.isEmpty) const Text('Aucun départ.'),
            if (trips != null && trips.isNotEmpty) ...[
              DropdownButtonFormField<int>(
                key: const Key('manifest-trip'),
                initialValue: _tripId,
                isExpanded: true,
                decoration: const InputDecoration(labelText: 'Départ'),
                items: [
                  for (final trip in trips)
                    DropdownMenuItem(
                      value: trip['id'] as int,
                      child: Text(
                        _label(trip),
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                      ),
                    ),
                ],
                onChanged: (id) {
                  setState(() {
                    _tripId = id;
                    _data = null;
                  });
                  _load();
                },
              ),
              const SizedBox(height: 12),
              TextField(
                key: const Key('manifest-search'),
                controller: _query,
                decoration: const InputDecoration(
                  prefixIcon: Icon(Icons.search),
                  hintText: 'Nom, téléphone, siège ou code',
                ),
                onChanged: (_) => setState(() {}),
              ),
              if (_data == null && _error == null)
                const Padding(
                  padding: EdgeInsets.all(24),
                  child: Center(child: CircularProgressIndicator()),
                ),
              if (_data != null) ...[
                CheckboxListTile(
                  contentPadding: EdgeInsets.zero,
                  controlAffinity: ListTileControlAffinity.leading,
                  value: _onlyWaiting,
                  title: Text(
                    'Pas encore contrôlés (${_passengers.where(manifestWaiting).length})',
                  ),
                  onChanged: (value) =>
                      setState(() => _onlyWaiting = value ?? false),
                ),
                Text(
                  '${seats['occupied']} passagers sur ${seats['capacity']} places · ${seats['checked']} contrôlés',
                ),
                const SizedBox(height: 8),
                if (_shown.isEmpty) const Text('Aucun passager.'),
                for (final row in _shown)
                  ListTile(
                    key: Key('passenger-${row['reference']}'),
                    contentPadding: EdgeInsets.zero,
                    leading: CircleAvatar(child: Text('${row['order']}')),
                    title: Text('${row['name']} · Siège ${row['seat']}'),
                    subtitle: Text(
                      '${row['from']} → ${row['to']}\n${row['paid'] == true ? row['status_display'] : 'Non payé'}',
                    ),
                    isThreeLine: true,
                    trailing: const Icon(Icons.chevron_right),
                    onTap: () => _open(row),
                  ),
              ],
            ],
          ],
        ),
      ),
    );
  }
}

/// Passager choisi : ses informations et son billet, même vendu par un collègue ou perdu par le client.
class _PassengerSheet extends ConsumerStatefulWidget {
  const _PassengerSheet({
    required this.row,
    required this.tripId,
    required this.canCheck,
    required this.onChecked,
  });

  final Map<String, dynamic> row;
  final int tripId;
  final bool canCheck;
  final Future<void> Function() onChecked;

  @override
  ConsumerState<_PassengerSheet> createState() => _PassengerSheetState();
}

class _PassengerSheetState extends ConsumerState<_PassengerSheet> {
  bool _busy = false;
  bool _checked = false;
  String? _message;

  String get _code => '${widget.row['reference']}';

  Future<void> _check() async {
    final row = widget.row;
    final ok = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('Valider ce billet ?'),
        content: Text(
          '${row['name']}, siège ${row['seat']}. Le passager est bien présent.',
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.of(context).pop(false),
            child: const Text('Annuler'),
          ),
          TextButton(
            onPressed: () => Navigator.of(context).pop(true),
            child: const Text('Valider'),
          ),
        ],
      ),
    );
    if (ok != true || !mounted) return;
    setState(() => _busy = true);
    try {
      await ref
          .read(apiClientProvider)
          .validateTicket(_code, expectedTripId: widget.tripId);
      ref.read(staffActivityProvider.notifier).changed();
      if (mounted) {
        setState(() {
          _checked = true;
          _message = 'Billet validé.';
        });
      }
      await widget.onChecked();
    } on ApiException catch (e) {
      if (mounted) setState(() => _message = e.message);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final row = widget.row;
    final paid = row['paid'] == true;
    final site = siteUrlFromApi();
    final link = '$site/t/${Uri.encodeComponent(_code)}';
    final whatsapp = '${row['whatsapp_number'] ?? ''}';
    final phone = '${row['phone'] ?? ''}';
    final seller = '${row['sold_by'] ?? ''}';
    return SingleChildScrollView(
      padding: const EdgeInsets.all(20),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Text(
            '${row['name']}',
            style: Theme.of(context).textTheme.titleLarge,
          ),
          const SizedBox(height: 8),
          Text('Téléphone : ${phone.isEmpty ? 'non renseigné' : phone}'),
          Text('Siège : ${row['seat']}'),
          Text('Trajet : ${row['from']} → ${row['to']}'),
          if ('${row['boarding'] ?? ''}'.isNotEmpty)
            Text('Montée : ${row['boarding']}'),
          Text('Vendu par : ${seller.isEmpty ? row['channel'] : seller}'),
          Text('Statut : ${paid ? row['status_display'] : 'Non payé'}'),
          const SizedBox(height: 12),
          if (!paid)
            const Text(
              'Réservation en attente de paiement : pas encore de billet.',
            )
          else ...[
            const Text('Code du billet'),
            SelectableText(
              _code,
              key: const Key('manifest-code'),
              style: Theme.of(context).textTheme.titleMedium,
            ),
            const SizedBox(height: 12),
            if (widget.canCheck && !_checked)
              FilledButton.icon(
                key: const Key('manifest-check'),
                icon: const Icon(Icons.check_circle_outline),
                label: Text(_busy ? 'Validation…' : 'Valider ce billet'),
                onPressed: _busy ? null : _check,
              ),
            OutlinedButton.icon(
              key: const Key('manifest-copy'),
              icon: const Icon(Icons.copy),
              label: const Text('Copier le code'),
              onPressed: () async {
                await Clipboard.setData(ClipboardData(text: _code));
                if (mounted) setState(() => _message = 'Code copié.');
              },
            ),
            if (site.isNotEmpty) ...[
              OutlinedButton.icon(
                icon: const Icon(Icons.open_in_new),
                label: const Text('Ouvrir le billet'),
                onPressed: () => launchUrl(
                  Uri.parse(link),
                  mode: LaunchMode.externalApplication,
                ),
              ),
              OutlinedButton.icon(
                icon: const Icon(Icons.chat_outlined),
                label: const Text('Envoyer par WhatsApp'),
                // Numéro calculé par le serveur ; sans numéro, WhatsApp demande le contact.
                onPressed: () => launchUrl(
                  Uri.https('wa.me', '/$whatsapp', {
                    'text':
                        'Bonjour ${row['name']}, voici votre billet AXIS Transport $_code : $link',
                  }),
                  mode: LaunchMode.externalApplication,
                ),
              ),
            ],
          ],
          if (_message != null) ...[
            const SizedBox(height: 12),
            Text(_message!, key: const Key('manifest-message')),
          ],
        ],
      ),
    );
  }
}
