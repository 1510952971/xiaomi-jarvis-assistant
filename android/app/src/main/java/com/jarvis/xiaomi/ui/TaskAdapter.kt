package com.jarvis.xiaomi.ui

import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.widget.Button
import android.widget.LinearLayout
import android.widget.TextView
import androidx.recyclerview.widget.RecyclerView
import com.jarvis.xiaomi.R
import com.jarvis.xiaomi.data.TaskPlan

class TaskAdapter(
    private val onChooseOption: (taskId: String, optionId: String) -> Unit,
) : RecyclerView.Adapter<TaskAdapter.VH>() {

    private var items: List<TaskPlan> = emptyList()

    fun submitList(list: List<TaskPlan>) {
        items = list
        notifyDataSetChanged()
    }

    override fun onCreateViewHolder(parent: ViewGroup, viewType: Int): VH {
        val view = LayoutInflater.from(parent.context).inflate(R.layout.item_task_plan, parent, false)
        return VH(view)
    }

    override fun onBindViewHolder(holder: VH, position: Int) {
        val task = items[position]
        holder.title.text = task.title
        holder.status.text = "状态：${task.status} · 规则：${task.autonomyLevel}" +
            (task.chosenOptionId?.let { " · 已选：$it" } ?: "")

        holder.optionsContainer.removeAllViews()
        if (task.status == "waiting_approval" && task.options.isNotEmpty()) {
            holder.optionsContainer.visibility = View.VISIBLE
            task.options.forEach { opt ->
                val btn = Button(holder.itemView.context).apply {
                    text = "${opt.mode}：${opt.description}"
                    isAllCaps = false
                    setOnClickListener { onChooseOption(task.id, opt.id) }
                }
                holder.optionsContainer.addView(btn)
            }
        } else {
            holder.optionsContainer.visibility = View.GONE
        }
    }

    override fun getItemCount(): Int = items.size

    class VH(view: View) : RecyclerView.ViewHolder(view) {
        val title: TextView = view.findViewById(R.id.tvTaskTitle)
        val status: TextView = view.findViewById(R.id.tvTaskStatus)
        val optionsContainer: LinearLayout = view.findViewById(R.id.llOptionsContainer)
    }
}
