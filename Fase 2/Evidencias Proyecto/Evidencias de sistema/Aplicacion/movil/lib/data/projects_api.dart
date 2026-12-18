import '../models/api_domain_models.dart';
import '../models/api_models.dart';
import 'api_client.dart';

/// Alta de proyectos y épicas y baja de proyectos: solo en modo API. No pasa por el
/// repositorio de datos (el modo demo no tiene este concepto). Sin reintento automático:
/// un resultado ambiguo se resuelve reconsultando (quien llama refresca los datos).
class ProjectsApi {
  ProjectsApi(this.client);
  final ApiClient client;

  Future<ApiApplication> createProject({required String name, String? description, String? color}) async {
    final clean = name.trim();
    final note = description?.trim() ?? '';
    final created = ApiApplication.fromJson(await client.request('/api/applications/', method: 'POST', body: {
      'name': clean,
      if (note.isNotEmpty) 'description': note,
      if (color != null) 'color': color,
    }));
    if (created.name != clean) invalid('resultado creación de proyecto');
    return created;
  }

  Future<ApiEpic> createEpic({required String projectId, required String title, String? description}) async {
    final clean = title.trim();
    final note = description?.trim() ?? '';
    final created = ApiEpic.fromJson(await client.request('/api/epics/', method: 'POST', body: {
      'application_id': projectId,
      'title': clean,
      if (note.isNotEmpty) 'description': note,
    }));
    if (created.epic.projectId != projectId || created.epic.name != clean) invalid('resultado creación de épica');
    return created;
  }

  Future<void> updateEpic(String id, {required String title, required String description}) async {
    final changed = ApiEpic.fromJson(await client.request(
      '/api/epics/${Uri.encodeComponent(id)}',
      method: 'PUT',
      body: {'title': title, 'description': description},
    )).epic;
    if (changed.id != id || changed.name != title || changed.description != description) {
      invalid('resultado edición de épica');
    }
  }

  Future<void> reorderEpic(String id, int index) async {
    final changed = ApiEpic.fromJson(await client.request(
      '/api/epics/${Uri.encodeComponent(id)}/reorder',
      method: 'PATCH',
      body: {'new_index': index},
    )).epic;
    if (changed.id != id || changed.orderIndex != index) invalid('resultado orden de épica');
  }

  Future<void> deleteEpic(String id) async {
    final result = await client.request('/api/epics/${Uri.encodeComponent(id)}', method: 'DELETE');
    if (result != null && result != '') invalid('resultado eliminación de épica');
  }

  /// Borrado duro en el servidor (arrastra épicas, tickets y su contenido): responde 204.
  Future<void> deleteProject(String projectId) async {
    final result = await client.request('/api/applications/${Uri.encodeComponent(projectId)}', method: 'DELETE');
    if (result != null && result != '') invalid('resultado borrado de proyecto');
  }
}
