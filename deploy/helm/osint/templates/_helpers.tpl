{{- define "osint.fullname" -}}
{{- .Release.Name | trunc 63 | trimSuffix "-" -}}
{{- end -}}

{{- define "osint.labels" -}}
app.kubernetes.io/name: osint
app.kubernetes.io/instance: {{ .Release.Name }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
helm.sh/chart: {{ .Chart.Name }}-{{ .Chart.Version }}
{{- end -}}

{{- define "osint.selector" -}}
app.kubernetes.io/name: osint
app.kubernetes.io/instance: {{ .Release.Name }}
{{- end -}}

{{- define "osint.esUrl" -}}
http://{{ include "osint.fullname" . }}-elasticsearch:9200
{{- end -}}

{{- define "osint.kibanaUrl" -}}
http://{{ include "osint.fullname" . }}-kibana:5601
{{- end -}}

{{- define "osint.image" -}}
{{ .Values.image.repository }}:{{ .Values.image.tag }}
{{- end -}}

{{/* Volume des enregistrements de rejeu : dossier du nœud, ou volume éphémère. */}}
{{- define "osint.replayVolume" -}}
{{- if .Values.replay.hostPath }}
hostPath:
  path: {{ .Values.replay.hostPath }}
  type: DirectoryOrCreate
{{- else }}
emptyDir: {}
{{- end }}
{{- end -}}

{{/* Variables communes au serveur MCP et aux agents. Les valeurs explicites priment sur le Secret. */}}
{{- define "osint.appEnv" -}}
envFrom:
  - secretRef:
      name: {{ .Values.envSecret }}
env:
  - name: OSINT_MODE
    value: {{ .Values.mode | quote }}
  - name: FUSION_IMAGES
    value: {{ .Values.fusionImages | quote }}
  - name: ES_URL
    value: {{ include "osint.esUrl" . }}
  - name: MCP_URL
    value: http://{{ include "osint.fullname" . }}-mcp:8000/mcp
{{- end -}}
