import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:url_launcher/url_launcher.dart';

import '../../core/session.dart';
import '../../shared/parcel_link.dart';

/// Client choisi dans « Clients » : nom et numéro remplissent la vente suivante, puis s'effacent.
class ClientPrefill extends Notifier<({String name, String phone})?> {
  @override
  ({String name, String phone})? build() => null;

  void choose(String name, String phone) => state = (name: name, phone: phone);

  ({String name, String phone})? take() {
    final value = state;
    state = null;
    return value;
  }
}

final clientPrefillProvider =
    NotifierProvider<ClientPrefill, ({String name, String phone})?>(ClientPrefill.new);

/// Même principe pour un colis. À part : l'écran de vente, gardé en mémoire, prendrait sinon ce client.
final parcelPrefillProvider =
    NotifierProvider<ClientPrefill, ({String name, String phone})?>(
      ClientPrefill.new,
    );

/// « 0197022606 » → « 01 97 02 26 06 ».
String spacedPhone(String phone) =>
    phone.replaceAllMapped(RegExp(r'(\d{2})(?=\d)'), (m) => '${m[1]} ');

/// Lien WhatsApp, message prêt : l'agent appuie lui-même sur « Envoyer ».
Uri whatsappThanksUri(String phone, String name) {
  final digits = phone.replaceAll(RegExp(r'\D'), '');
  final international = digits.length <= 10 ? '229$digits' : digits;
  final text =
      'Bonjour $name, merci d\'être passé dans notre agence pour votre transport. '
      'Nous espérons que vous avez passé un très bon voyage.';
  return Uri.https('wa.me', '/$international', {'text': text});
}

/// Clients passés par l'agence (tous les agents) : recherche par nom ou numéro.
class ClientsScreen extends ConsumerStatefulWidget {
  const ClientsScreen({super.key});

  @override
  ConsumerState<ClientsScreen> createState() => _ClientsScreenState();
}

class _ClientsScreenState extends ConsumerState<ClientsScreen> {
  final _query = TextEditingController();
  Timer? _debounce;
  List<Map<String, dynamic>>? _rows;
  String? _error;

  @override
  void initState() {
    super.initState();
    _load();
  }

  @override
  void dispose() {
    _debounce?.cancel();
    _query.dispose();
    super.dispose();
  }

  Future<void> _load() async {
    try {
      final data = await ref.read(apiClientProvider).staffClients(_query.text.trim());
      if (!mounted) return;
      setState(() {
        _rows = (data['results'] as List).cast<Map<String, dynamic>>();
        _error = null;
      });
    } catch (_) {
      if (mounted) setState(() => _error = 'La liste des clients n’a pas pu être chargée.');
    }
  }

  @override
  Widget build(BuildContext context) {
    final rows = _rows;
    return Scaffold(
      appBar: AppBar(title: const Text('Clients')),
      body: Column(
        children: [
          Padding(
            padding: const EdgeInsets.all(16),
            child: TextField(
              controller: _query,
              autofocus: true,
              decoration: const InputDecoration(
                prefixIcon: Icon(Icons.search),
                hintText: 'Nom ou numéro de téléphone',
              ),
              onChanged: (_) {
                _debounce?.cancel();
                _debounce = Timer(const Duration(milliseconds: 300), _load);
              },
            ),
          ),
          Expanded(
            child: _error != null
                ? Center(child: Text(_error!))
                : rows == null
                    ? const Center(child: CircularProgressIndicator())
                    : rows.isEmpty
                        ? const Center(child: Text('Aucun client.'))
                        : ListView.separated(
                            itemCount: rows.length,
                            separatorBuilder: (_, _) => const Divider(height: 1),
                            itemBuilder: (context, index) {
                              final row = rows[index];
                              final name = '${row['name'] ?? ''}'.trim();
                              return ListTile(
                                title: Text(name.isEmpty ? 'Nom inconnu' : name),
                                subtitle: Text(
                                  '${spacedPhone('${row['phone']}')} · ${row['tickets']} billet(s) · ${row['parcels']} colis',
                                ),
                                trailing: const Icon(Icons.chevron_right),
                                onTap: () => Navigator.of(context).push(
                                  MaterialPageRoute<void>(
                                    builder: (_) => ClientFileScreen(phone: '${row['phone']}'),
                                  ),
                                ),
                              );
                            },
                          ),
          ),
        ],
      ),
    );
  }
}

/// Fiche d'un client : historique, vente préremplie, remerciement WhatsApp.
class ClientFileScreen extends ConsumerWidget {
  const ClientFileScreen({super.key, required this.phone});

  final String phone;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    return Scaffold(
      appBar: AppBar(title: const Text('Fiche client')),
      body: FutureBuilder<Map<String, dynamic>>(
        future: ref.read(apiClientProvider).staffClient(phone),
        builder: (context, snapshot) {
          if (snapshot.hasError) {
            return const Center(child: Text('La fiche du client n’a pas pu être chargée.'));
          }
          final data = snapshot.data;
          if (data == null) return const Center(child: CircularProgressIndicator());
          final name = '${data['name'] ?? ''}'.trim();
          final tickets = (data['tickets'] as List).cast<Map<String, dynamic>>();
          final parcels = (data['parcels'] as List).cast<Map<String, dynamic>>();
          return ListView(
            padding: const EdgeInsets.all(16),
            children: [
              Text(name.isEmpty ? 'Nom inconnu' : name, style: Theme.of(context).textTheme.titleLarge),
              const SizedBox(height: 4),
              Text(spacedPhone(phone), style: Theme.of(context).textTheme.titleMedium),
              const SizedBox(height: 16),
              FilledButton.icon(
                icon: const Icon(Icons.confirmation_number_outlined),
                label: const Text('Vendre un billet'),
                onPressed: () {
                  ref.read(clientPrefillProvider.notifier).choose(name, phone);
                  // Routeur lu avant de fermer la fiche : son contexte n'existe plus ensuite.
                  final router = GoRouter.of(context);
                  Navigator.of(context).popUntil((route) => route.isFirst);
                  router.go('/vendre');
                },
              ),
              const SizedBox(height: 8),
              OutlinedButton.icon(
                icon: const Icon(Icons.inventory_2_outlined),
                label: const Text('Enregistrer un colis'),
                onPressed: () {
                  ref.read(parcelPrefillProvider.notifier).choose(name, phone);
                  final router = GoRouter.of(context);
                  Navigator.of(context).popUntil((route) => route.isFirst);
                  router.push('/staff/colis');
                },
              ),
              const SizedBox(height: 8),
              OutlinedButton.icon(
                icon: const Icon(Icons.chat_outlined),
                label: const Text('WhatsApp : remercier'),
                onPressed: () => launchUrl(whatsappThanksUri(phone, name), mode: LaunchMode.externalApplication),
              ),
              const SizedBox(height: 24),
              Text('Billets (${tickets.length})', style: Theme.of(context).textTheme.titleMedium),
              for (final t in tickets)
                ListTile(
                  contentPadding: EdgeInsets.zero,
                  title: Text('${t['route']}'),
                  subtitle: Text('${t['departure_at'] ?? ''} · siège ${t['seat']} · ${t['amount']} FCFA'),
                  trailing: Text('${t['status_display']}'),
                ),
              const SizedBox(height: 16),
              Text('Colis envoyés (${parcels.length})', style: Theme.of(context).textTheme.titleMedium),
              for (final p in parcels)
                ListTile(
                  contentPadding: EdgeInsets.zero,
                  title: Text('${p['route']}'),
                  subtitle: Text(
                    '${p['tracking_number']} · ${p['status_display']}',
                  ),
                  trailing: IconButton(
                    tooltip: 'Partager le colis',
                    icon: const Icon(Icons.share_outlined),
                    onPressed: () => shareParcel('${p['tracking_number']}'),
                  ),
                ),
            ],
          );
        },
      ),
    );
  }
}
