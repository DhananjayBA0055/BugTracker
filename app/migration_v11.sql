-- Preserve every issue row; normalize only the regression field's legacy values.
UPDATE issues
SET data=jsonb_set(
    data,
    '{regression}',
    to_jsonb(CASE lower(data->>'regression') WHEN 'yes' THEN 'Yes' ELSE 'No' END),
    false
)
WHERE lower(data->>'regression') IN ('yes','no');

-- This shared master is used by boolean intake fields. Keep its three canonical
-- choices and remove case-variant duplicate option entries from its JSON array.
UPDATE settings
SET data=jsonb_set(data,'{Yes/No}','["Yes","No","NA"]'::jsonb,false)
WHERE key='lists' AND jsonb_typeof(data->'Yes/No')='array';

INSERT INTO schema_versions(version) VALUES(11) ON CONFLICT DO NOTHING;
