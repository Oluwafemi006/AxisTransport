import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:url_launcher/url_launcher.dart';

import '../../../core/phone_rules.dart';
import '../../../core/session.dart';
import '../../../core/theme/axis_spacing.dart';
import '../../../core/widgets/system_insets.dart';
import '../../sales/sale_models.dart';
import '../domain/boarding_row.dart';

/// « Montées à confirmer » : places réservées en cours de ligne sur les départs du jour, par ville.
class BoardingsScreen extends ConsumerStatefulWidget {
  const BoardingsScreen({super.key});

  @override
  ConsumerState<BoardingsScreen> createState() => _BoardingsScreenState();
}

class _BoardingsScreenState extends ConsumerState<BoardingsScreen> {
  List<(SaleTrip, List<BoardingRow>)>? _trips;
  String? _error;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    final api = ref.read(apiClientProvider);
    try {
      final payload = await api.saleOptions();
      final trips = (payload['trips'] as List? ?? const [])
          .whereType<Map>()
          .map((item) => SaleTrip.fromJson(Map<String, dynamic>.from(item)));
      final rows = <(SaleTrip, List<BoardingRow>)>[];
      for (final trip in trips) {
        rows.add((trip, await api.tripBoardings(trip.id)));
      }
      if (mounted) setState(() { _trips = rows; _error = null; });
    } catch (error) {
      if (mounted) setState(() => _error = 'La liste n’a pas pu être chargée. $error');
    }
  }

  Future<void> _edit(BoardingRow row) async {
    final value = await showDialog<String>(
      context: context,
      builder: (_) => _EmergencyDialog(initial: row.emergencyContact),
    );
    if (value == null || !mounted) return;
    final messenger = ScaffoldMessenger.of(context);
    try {
      await ref.read(apiClientProvider).saveEmergencyContact(row.booking!, value);
      messenger.showSnackBar(const SnackBar(content: Text('Contact d’urgence enregistré.')));
      await _load();
    } catch (error) {
      messenger.showSnackBar(SnackBar(content: Text('Non enregistré. $error')));
    }
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final trips = _trips;
    return Scaffold(
      appBar: AppBar(
        title: const Text('Montées à confirmer'),
        actions: [IconButton(onPressed: _load, icon: const Icon(Icons.refresh), tooltip: 'Actualiser')],
      ),
      body: _error != null
          ? Padding(padding: const EdgeInsets.all(AxisSpacing.s16), child: Text(_error!))
          : trips == null
          ? const Center(child: CircularProgressIndicator())
          : ListView(
              padding: withSystemInsets(context, const EdgeInsets.all(AxisSpacing.s16), bottom: true),
              children: [
                if (trips.every((item) => item.$2.isEmpty))
                  const Text('Aucune montée intermédiaire sur les départs d’aujourd’hui.'),
                for (final (trip, rows) in trips)
                  if (rows.isNotEmpty) ...[
                    Text(trip.label, style: theme.textTheme.titleMedium),
                    for (final row in rows)
                      Card(
                        child: Padding(
                          padding: const EdgeInsets.all(AxisSpacing.s12),
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Text('${row.city} · siège ${row.seat}', style: theme.textTheme.titleSmall),
                              Text(row.name),
                              if (row.checked) const Text('Déjà monté'),
                              Text('Urgence : ${row.emergencyContact.isEmpty ? 'À renseigner' : row.emergencyContact}'),
                              Wrap(
                                spacing: AxisSpacing.s8,
                                children: [
                                  if (row.phone.isNotEmpty)
                                    TextButton.icon(
                                      onPressed: () => launchUrl(Uri(scheme: 'tel', path: row.phone.replaceAll(RegExp(r'[^+0-9]'), ''))),
                                      icon: const Icon(Icons.call),
                                      label: Text(row.phone),
                                    ),
                                  if (row.booking != null)
                                    TextButton(onPressed: () => _edit(row), child: const Text('Modifier l’urgence')),
                                ],
                              ),
                            ],
                          ),
                        ),
                      ),
                  ],
              ],
            ),
    );
  }
}

class _EmergencyDialog extends StatefulWidget {
  const _EmergencyDialog({required this.initial});
  final String initial;

  @override
  State<_EmergencyDialog> createState() => _EmergencyDialogState();
}

class _EmergencyDialogState extends State<_EmergencyDialog> {
  late final _value = TextEditingController(text: widget.initial);
  String? _error;

  @override
  void dispose() {
    _value.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
    title: const Text('Contact d’urgence'),
    content: TextField(
      key: const Key('emergency-edit'),
      controller: _value,
      keyboardType: TextInputType.phone,
      decoration: InputDecoration(errorText: _error),
    ),
    actions: [
      TextButton(onPressed: () => Navigator.of(context).pop(), child: const Text('Annuler')),
      FilledButton(
        onPressed: () {
          if (!isPlausiblePhone(_value.text)) {
            setState(() => _error = 'Saisissez un téléphone.');
            return;
          }
          Navigator.of(context).pop(_value.text.trim());
        },
        child: const Text('Enregistrer'),
      ),
    ],
  );
}
