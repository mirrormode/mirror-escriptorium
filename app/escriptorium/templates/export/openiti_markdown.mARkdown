{% load export_tags %}######OpenITI#

{% if part.source %}
#META# SOURCE: {{ part.source }}
{% endif %}
#META# CREATED: {{ part.created_at|date:'c' }}

#META# LAST CHANGE: {{ part.updated_at|date:'c' }}

#META# CREATED BY: eScriptorium v{{ version }}

#META# IMAGE FILENAME: {{ part.filename }}

#META# IMAGE WIDTH: {{ part.image.width  }}

#META# IMAGE HEIGHT: {{ part.image.height  }}


#META#Header#End#

{% for line in lines %}~~{{ line.content }}
{% endfor %}