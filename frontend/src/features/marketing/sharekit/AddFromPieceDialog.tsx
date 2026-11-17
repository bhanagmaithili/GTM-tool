import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { useListContentPieces } from "@/shared/api/generated/content/content";
import { getGetShareKitQueryKey, useCreateShareKitItem } from "@/shared/api/generated/share-kit/share-kit";
import { Button, Dialog, Field, Select, toast } from "@/shared/ui";
import { errorText } from "./kit";

/** Put an approved piece into the kit: its text and link are copied in, and can be edited after. Nothing is posted. */
export function AddFromPieceDialog({ onClose }: { onClose: () => void }) {
  const queryClient = useQueryClient();
  const pieces = useListContentPieces({ scope: "all", status: "approved" });
  const create = useCreateShareKitItem();
  const [pieceId, setPieceId] = useState("");

  const save = async () => {
    if (!pieceId) return;
    try {
      await create.mutateAsync({ data: { piece_id: pieceId } });
      toast.success("Added to the share kit");
      void queryClient.invalidateQueries({ queryKey: getGetShareKitQueryKey() });
      onClose();
    } catch (error) {
      toast.error(errorText(error, "That wasn't added"));
    }
  };

  return (
    <Dialog
      open
      onOpenChange={(open) => !open && !create.isPending && onClose()}
      title="Add to the share kit"
      description="Pick an approved piece. Staff see its text and get their own tracked link. Nothing is posted."
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" disabled={!pieceId} loading={create.isPending} onClick={() => void save()}>
            Add to the kit
          </Button>
        </>
      }
    >
      <Field label="Approved piece">
        <Select value={pieceId} onChange={(event) => setPieceId(event.target.value)} aria-label="Approved piece">
          <option value="">{pieces.isLoading ? "Loading..." : "Choose a piece"}</option>
          {(pieces.data ?? []).map((piece) => (
            <option key={piece.id} value={piece.id}>
              {piece.title}
            </option>
          ))}
        </Select>
      </Field>
    </Dialog>
  );
}
