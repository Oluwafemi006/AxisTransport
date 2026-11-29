import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/session.dart';
import '../../core/widgets/system_insets.dart';
import 'report_models.dart';
import 'report_screen.dart';

/// Notifications enregistrées par le serveur (voyage raté) ; aucun envoi WhatsApp ni SMS.
class NotificationsScreen extends ConsumerStatefulWidget {
  const NotificationsScreen({super.key});

  @override
  ConsumerState<NotificationsScreen> createState() => _NotificationsScreenState();
}

class _NotificationsScreenState extends ConsumerState<NotificationsScreen> {
  List<ClientNotice>? _rows;
  String? _error;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    try {
      final rows = await ref.read(apiClientProvider).notifications();
      if (mounted) setState(() => _rows = rows);
    } catch (error) {
      if (mounted) setState(() => _error = '$error');
    }
  }

  Future<void> _open(ClientNotice row) async {
    final api = ref.read(apiClientProvider);
    final navigator = Navigator.of(context);
    try {
      await api.readNotification(row.id);
    } catch (_) {
      // L'accusé de lecture est facultatif.
    }
    if (row.ticket != null) {
      await navigator.push(MaterialPageRoute<bool>(builder: (_) => ReportScreen(ticket: '${row.ticket}')));
    }
    await _load();
  }

  @override
  Widget build(BuildContext context) {
    final rows = _rows;
    return Scaffold(
      appBar: AppBar(title: const Text('Notifications')),
      body: ListView(
        padding: withSystemInsets(context, const EdgeInsets.all(16), bottom: true),
        children: [
          if (_error != null) Text(_error!)
          else if (rows == null) const Center(child: CircularProgressIndicator())
          else if (rows.isEmpty) const Text('Aucune notification.')
          else
            for (final row in rows)
              ListTile(
                leading: Icon(row.read ? Icons.notifications_none : Icons.notifications_active),
                title: Text(row.text),
                onTap: () => _open(row),
              ),
        ],
      ),
    );
  }
}
